# -*- coding: utf-8 -*-
"""PIL 图像管线、形状/描边/阴影、七层 ICO 与纯函数渲染。"""
import math
import os
from io import BytesIO
from typing import List, Optional, Tuple
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
from .qt_compat import QImage, QImageReader, QPixmap
from .constants import *
from .models import NormalizedCrop, RenderStyle

# ---------------------------------------------------------------- 图标处理

def qimage_to_pil(img: QImage) -> Image.Image:
    """QImage -> PIL.Image(RGBA)。"""
    if img.isNull():
        raise ValueError("图像为空")
    converted = img.convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = converted.width(), converted.height()
    ptr = converted.constBits()
    # PySide6 返回 memoryview；PyQt6 返回 sip.voidptr，必须先 setsize 才能转 bytes
    if hasattr(ptr, "setsize"):
        ptr.setsize(converted.sizeInBytes())
    data = bytes(ptr)
    # bytesPerLine 可能大于 width*4，需要按行裁剪
    bpl = converted.bytesPerLine()
    if bpl != width * 4:
        rows = []
        for y in range(height):
            rows.append(data[y * bpl: y * bpl + width * 4])
        data = b"".join(rows)
    return Image.frombytes("RGBA", (width, height), data)


def pil_to_qpixmap(img: Image.Image) -> QPixmap:
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    qimg = QImage(data, img.width, img.height, img.width * 4, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())


def pil_to_qimage(img: Image.Image) -> QImage:
    """线程安全地转 QImage；不要在 worker 线程里构造 QPixmap。"""
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    qimg = QImage(data, img.width, img.height, img.width * 4,
                  QImage.Format.Format_RGBA8888)
    return qimg.copy()


def _pil_to_qimage_transposed(img: Image.Image) -> QImage:
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    return pil_to_qimage(img)


def load_image_qimage(path: str) -> QImage:
    """读取任意受支持的图片文件为 QImage。

    ICO 交给 PIL 解析，才能拿到 256×256 的最大层（Qt 只返回 16×16 首帧）；
    其他格式先走 Qt（带 EXIF 方向），失败时用 PIL 兜底（打包后即便缺
    Qt 的 WebP 插件也能导入）。
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".ico":
        with Image.open(path) as im:
            best = im.ico.sizes() if hasattr(im, "ico") else {im.size}
            im.size = max(best, key=lambda s: s[0] * s[1])
            im.load()
            return _pil_to_qimage_transposed(im)

    reader = QImageReader(path)
    reader.setAutoTransform(True)
    img = reader.read()
    if not img.isNull():
        return img

    with Image.open(path) as im:
        im.load()
        return _pil_to_qimage_transposed(im)


def load_image_bytes_qimage(data: bytes) -> QImage:
    """从剪贴板等内存数据解码；PIL 能处理的格式都支持。"""
    with Image.open(BytesIO(data)) as im:
        im.load()
        return _pil_to_qimage_transposed(im)


def compose_frame(base: Image.Image, frame_w: int, frame_h: int, scale_ref: int,
                  shape: str, radius_percent: float, stroke_px: int,
                  stroke_color, shadow, dynamic_shadow: bool = True) -> Image.Image:
    """把裁剪结果合成为一张图标帧：蒙版 -> 描边 -> 阴影，尺寸为 frame_w x frame_h。

    scale_ref 是描边/阴影的基准尺寸（通常为 256），用于把参数换算到当前帧。
    dynamic_shadow=False 保留旧版固定 6% 边距行为，供既有兼容性断言使用。
    """
    # 开阴影时按短边留固定比例空间；不留 1px 的“假边距”
    use_shadow = bool(shadow) and min(frame_w, frame_h) >= SHADOW_MIN_SIZE
    margin = 0
    if use_shadow:
        margin = int(round(min(frame_w, frame_h) * SHADOW_MARGIN))
        margin = max(0, min(margin, min(frame_w, frame_h) // 3))
        # 大距离/大模糊会超出 6% 边距；按 scale_ref 比例换算，小尺寸不会过度缩窄本体。
        dist, _ang, _op, blur_px = shadow
        scale = float(scale_ref) / 256.0
        if dynamic_shadow and min(frame_w, frame_h) >= 64 and (
            dist * scale > 20 or blur_px * scale > 12
        ):
            needed = int(round((dist + blur_px * 2.0 + 2) * scale))
            margin = max(margin, min(needed, min(frame_w, frame_h) // 3))

    aw = max(8, frame_w - margin * 2)
    ah = max(8, frame_h - margin * 2)

    art = base.resize((aw, ah), Image.Resampling.LANCZOS)
    if shape != SHAPE_SQUARE:
        art = apply_shape_mask(art, shape, radius_percent)
    if stroke_px > 0:
        scaled = max(1, int(round(stroke_px * scale_ref / 256.0)))
        art = apply_stroke(art, shape, radius_percent, scaled, stroke_color)

    frame = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
    frame.paste(art, ((frame_w - aw) // 2, (frame_h - ah) // 2), art)

    if use_shadow:
        dist, ang, op, blur_px = shadow
        frame = apply_shadow(
            frame, dist * scale_ref / 256.0, ang, op, blur_px * scale_ref / 256.0
        )
    return frame


def save_multi_size_ico(
    img: Image.Image,
    ico_path: str,
    shape: str = SHAPE_SQUARE,
    radius_percent: float = 0.0,
    stroke_px: int = 0,
    stroke_color=(255, 255, 255),
    shadow=None,
    dynamic_shadow: bool = True,
) -> None:
    """生成 7 个层级的 ICO。帧尺寸跟随裁剪宽高比（不强制正方形）。"""
    base = img.convert("RGBA")
    bw, bh = base.size
    aspect = bw / float(bh)

    frames: List[Tuple[Tuple[int, int], bytes]] = []
    for size in ICO_SIZES:
        s_len = size[0]
        if abs(aspect - 1.0) < 1e-3:
            fw = fh = s_len
        elif aspect > 1.0:
            fw = s_len
            fh = max(8, int(round(s_len / aspect)))
        else:
            fh = s_len
            fw = max(8, int(round(s_len * aspect)))

        frame = compose_frame(
            base, fw, fh, s_len, shape, radius_percent, stroke_px, stroke_color,
            shadow, dynamic_shadow,
        )

        buf = BytesIO()
        frame.save(buf, format="PNG", optimize=True)
        frames.append(((fw, fh), buf.getvalue()))

    _write_ico_file(frames, ico_path)

    with Image.open(ico_path) as check:
        got = check.ico.sizes() if hasattr(check, "ico") else set()
    if len(got) != len(ICO_SIZES):
        raise ValueError(f"ICO 层级数量异常: {len(got)} != {len(ICO_SIZES)}")


def _write_ico_file(frames: List[Tuple[Tuple[int, int], bytes]], ico_path: str) -> None:
    """手工拼装 ICO 容器（ICONDIR + ICONDIRENTRY + PNG 帧）。"""
    import struct

    header = struct.pack("<HHH", 0, 1, len(frames))
    entries = b""
    payload = b""
    offset = 6 + 16 * len(frames)
    for size, data in frames:
        w = 0 if size[0] >= 256 else size[0]
        h = 0 if size[1] >= 256 else size[1]
        entries += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        payload += data
    with open(ico_path, "wb") as f:
        f.write(header + entries + payload)


def shape_mask(size, shape: str, radius_percent: float = 0.0,
               supersample: int = SUPERSAMPLE) -> Image.Image:
    """生成形状蒙版（L 模式）。size 可传 int 或 (宽, 高)，支持非正方形。"""
    if isinstance(size, (tuple, list)):
        w, h = max(1, int(size[0])), max(1, int(size[1]))
    else:
        w = h = max(1, int(size))

    if shape == SHAPE_SQUARE:
        return Image.new("L", (w, h), 255)
    if shape == SHAPE_ROUNDED and float(radius_percent) <= 0.0:
        return Image.new("L", (w, h), 255)

    ss = max(1, supersample)
    big = (w * ss, h * ss)
    mask = Image.new("L", big, 0)
    draw = ImageDraw.Draw(mask)
    if shape == SHAPE_CIRCLE:
        draw.ellipse((0, 0, big[0] - 1, big[1] - 1), fill=255)
    else:
        radius = int(round(min(w, h) * ss * max(0.0, min(0.5, float(radius_percent)))))
        radius = max(1, min(radius, min(big) // 2))
        draw.rounded_rectangle((0, 0, big[0] - 1, big[1] - 1), radius=radius, fill=255)
    return mask.resize((w, h), Image.Resampling.LANCZOS)


def apply_shape_mask(img: Image.Image, shape: str, radius_percent: float = 0.0) -> Image.Image:
    """把形状蒙版合成到 RGBA 图像的 Alpha 通道（形状外 Alpha 严格为 0）。"""
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    if shape == SHAPE_SQUARE:
        return img
    if shape == SHAPE_ROUNDED and float(radius_percent) <= 0.0:
        return img

    mask = shape_mask(img.size, shape, radius_percent)
    out = img.copy()
    # 必须与原 Alpha 相乘，不能直接用蒙版覆盖，否则透明 PNG 的透明区会被填成不透明
    out.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
    return out


def apply_stroke(img: Image.Image, shape: str, radius_percent: float,
                 stroke_px: int, color) -> Image.Image:
    """沿形状外轮廓内侧绘制等宽描边（支持非正方形）。"""
    if stroke_px <= 0:
        return img
    if img.mode != "RGBA":
        img = img.convert("RGBA")

    w, h = img.size
    pad = max(1, min(int(stroke_px), min(w, h) // 4))
    iw, ih = w - pad * 2, h - pad * 2
    if iw < 8 or ih < 8:
        return img

    full = shape_mask((w, h), shape, radius_percent)
    inner_mask = shape_mask((iw, ih), shape, radius_percent)

    inner_canvas = Image.new("L", (w, h), 0)
    inner_canvas.paste(inner_mask, (pad, pad))
    band = ImageChops.subtract(full, inner_canvas)

    art = img.resize((iw, ih), Image.Resampling.LANCZOS)
    art.putalpha(ImageChops.multiply(art.getchannel("A"), inner_mask))

    art_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    art_canvas.paste(art, (pad, pad), art)

    rgba = tuple(color)
    if len(rgba) == 3:
        rgba = rgba + (255,)
    # 独立纯色层：band 决定形状覆盖范围，颜色 A 决定描边不透明度。
    # 用 alpha_composite 而不是 paste，避免半透明描边与抗锯齿内边缘叠加时发黑/偏色。
    stroke_alpha = band.point(lambda v: int(round(v * rgba[3] / 255.0)))
    stroke_layer = Image.new("RGBA", (w, h), rgba[:3] + (0,))
    stroke_layer.putalpha(stroke_alpha)

    out = Image.alpha_composite(art_canvas, stroke_layer)
    out.putalpha(ImageChops.multiply(out.getchannel("A"), full))
    return out


def apply_shadow(img: Image.Image, distance: float, angle_deg: float,
                 opacity: int, blur: float) -> Image.Image:
    """按 PS 逻辑在图层下方绘制投影：方位角、距离、不透明度、模糊。"""
    if opacity <= 0 or (distance <= 0 and blur <= 0):
        return img
    if img.mode != "RGBA":
        img = img.convert("RGBA")

    w, h = img.size
    rad = math.radians(angle_deg)
    dx = distance * math.cos(rad)
    dy = distance * math.sin(rad)

    alpha = img.getchannel("A")
    shifted = Image.new("L", (w, h), 0)
    shifted.paste(alpha, (int(round(dx)), int(round(dy))))

    if blur > 0:
        shifted = shifted.filter(ImageFilter.GaussianBlur(float(blur)))
    if opacity < 100:
        factor = max(0, min(100, int(opacity))) / 100.0
        shifted = shifted.point(lambda v: int(v * factor))

    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow.putalpha(shifted)
    return Image.alpha_composite(shadow, img)


def resize_rgba(img: Image.Image, size: int) -> Image.Image:
    """等比缩放到 size×size 画布内并居中，保留 alpha（不拉伸）。"""
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    if img.width == size and img.height == size:
        return img
    scale = size / float(max(img.width, img.height))
    nw = max(1, int(round(img.width * scale)))
    nh = max(1, int(round(img.height * scale)))
    art = img.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(art, ((size - nw) // 2, (size - nh) // 2), art)
    return canvas


def render_cropped_pil(source_pil: Image.Image, crop: NormalizedCrop,
                       out_size: Optional[int] = 512) -> Optional[Image.Image]:
    """纯函数：按归一化裁剪从原图取图；out_size=None 返回原始裁剪像素。"""
    if source_pil is None or crop is None:
        return None
    if source_pil.mode != "RGBA":
        source_pil = source_pil.convert("RGBA")
    crop = NormalizedCrop(crop.x, crop.y, crop.w, crop.h,
                          crop.zoom, crop.lock_aspect).clamp()
    x1, y1, x2, y2 = crop.to_pixel_box(source_pil.width, source_pil.height)
    if x2 <= x1 or y2 <= y1:
        return None
    if crop.lock_aspect:
        side = min(x2 - x1, y2 - y1)
        box = (x1, y1, x1 + side, y1 + side)
        target = (side, side) if out_size is None else (out_size, out_size)
    else:
        bw, bh = x2 - x1, y2 - y1
        box = (x1, y1, x2, y2)
        if out_size is None:
            target = (bw, bh)
        elif bw >= bh:
            target = (out_size, max(1, int(round(out_size * bh / bw))))
        else:
            target = (max(1, int(round(out_size * bw / bh))), out_size)
    result = source_pil.crop(box)
    if result.size != target:
        result = result.resize(target, Image.Resampling.LANCZOS)
    return result


def render_icon_pil(source_pil: Image.Image, crop: NormalizedCrop,
                    style: RenderStyle, out_size: Optional[int] = 512) -> Optional[Image.Image]:
    """纯函数：裁剪 + 形状/描边/阴影，供预览、导出和写盘复用。"""
    base = render_cropped_pil(source_pil, crop, out_size)
    if base is None:
        return None
    w, h = base.size
    if out_size is None:
        out_size = max(w, h)
    if w >= h:
        fw, fh = out_size, max(8, int(round(out_size * h / w)))
    else:
        fw, fh = max(8, int(round(out_size * w / h))), out_size
    return compose_frame(
        base, fw, fh, out_size, style.shape, style.radius_percent,
        style.stroke_px, style.stroke_color, style.shadow,
    )
