# -*- coding: utf-8 -*-
"""生成 DriveIcon Studio 应用图标 app.ico

构图：
  · 圆角方形铭牌（蓝色垂直渐变）
  · 白色驱动器实体（圆角矩形 + 面板开槽 + 指示灯）
  · ST2 以负空间刻在驱动器面板上，与几何统一权重
  · 四角裁切角标（暗示"裁剪/替换"语义），小尺寸自动省略
"""
import os
import struct
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

S = 2048                      # 主画布
BLUE_TOP = (59, 130, 246)     # #3B82F6
BLUE_BOT = (29, 78, 216)      # #1D4ED8
ACCENT = (37, 99, 235)        # #2563EB
WHITE = (255, 255, 255, 255)

SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
FONT_BOLD = r"C:\Windows\Fonts\arialbd.ttf"

OUT_DIR = os.path.dirname(os.path.abspath(__file__))


def vertical_gradient(size):
    grad = Image.new("RGBA", (size, size))
    dr = ImageDraw.Draw(grad)
    for y in range(size):
        t = y / (size - 1)
        color = tuple(
            int(BLUE_TOP[i] + (BLUE_BOT[i] - BLUE_TOP[i]) * t) for i in range(3)
        ) + (255,)
        dr.line([(0, y), (size, y)], fill=color)
    return grad


def rounded_mask(size, radius):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def draw_badge(with_text=True, with_brackets=True, body_scale=1.0,
               slot_ratio=0.095, with_led=True):
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    badge = vertical_gradient(S)
    canvas.paste(badge, (0, 0), rounded_mask(S, int(S * 0.225)))

    d = ImageDraw.Draw(canvas)

    # 驱动器实体
    x0, y0, x1, y1 = 420, 610, 1628, 1428
    if body_scale != 1.0:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        w, h = (x1 - x0) * body_scale, (y1 - y0) * body_scale
        x0, x1 = cx - w / 2, cx + w / 2
        y0, y1 = cy - h / 2, cy + h / 2
    radius = 118 if body_scale <= 1.1 else 92
    d.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=WHITE)

    # 面板开槽（+ 指示灯）
    h = y1 - y0
    slot_y0 = y0 + h * 0.62
    slot_y1 = slot_y0 + h * slot_ratio
    d.rounded_rectangle(
        (x0 + 118, slot_y0, x1 - 118, slot_y1),
        radius=max(12, int((slot_y1 - slot_y0) / 2)), fill=ACCENT + (255,),
    )
    if with_led:
        led = (y1 - y0) * 0.075
        d.ellipse(
            (x1 - 168, slot_y1 + 30, x1 - 168 + led, slot_y1 + 30 + led),
            fill=ACCENT + (255,),
        )

    # ST2 负空间刻字
    if with_text:
        try:
            font = ImageFont.truetype(FONT_BOLD, 330)
        except OSError:
            font = ImageFont.load_default()
        text, spacing = "ST2", 22
        widths = [d.textlength(ch, font=font) for ch in text]
        total = sum(widths) + spacing * (len(text) - 1)
        x = (S - total) / 2
        center_y = (y0 + slot_y0) / 2 + 8
        for ch, w in zip(text, widths):
            d.text((x, center_y), ch, font=font, fill=ACCENT + (255,), anchor="lm")
            x += w + spacing

    # 四角裁切角标
    if with_brackets:
        arm, th = 300, 74
        L, T, R, B = 252, 252, 1796, 1796
        for cx, cy, dx, dy in ((L, T, 1, 1), (R, T, -1, 1), (L, B, 1, -1), (R, B, -1, -1)):
            if dx > 0:
                hx0, hx1 = cx, cx + arm
            else:
                hx0, hx1 = cx - arm, cx
            d.rectangle((hx0, cy - th / 2, hx1, cy + th / 2), fill=WHITE)
            if dy > 0:
                vy0, vy1 = cy, cy + arm
            else:
                vy0, vy1 = cy - arm, cy
            d.rectangle((cx - th / 2, vy0, cx + th / 2, vy1), fill=WHITE)

    return canvas


def write_ico(frames, path):
    header = struct.pack("<HHH", 0, 1, len(frames))
    entries, payload = b"", b""
    offset = 6 + 16 * len(frames)
    for size, data in frames:
        w = 0 if size[0] >= 256 else size[0]
        h = 0 if size[1] >= 256 else size[1]
        entries += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        payload += data
    with open(path, "wb") as f:
        f.write(header + entries + payload)


def main():
    master_full = draw_badge(with_text=True, with_brackets=True)
    master_mid = draw_badge(with_text=False, with_brackets=True, body_scale=1.06)
    master_small = draw_badge(with_text=False, with_brackets=False,
                              body_scale=1.22, slot_ratio=0.165, with_led=False)

    frames = []
    previews = {}
    for size in SIZES:
        if size[0] >= 48:
            source = master_full
        elif size[0] >= 32:
            source = master_mid
        else:
            source = master_small
        frame = source.resize(size, Image.Resampling.LANCZOS)
        buf = BytesIO()
        frame.save(buf, format="PNG", optimize=True)
        frames.append((size, buf.getvalue()))
        previews[size[0]] = frame

    ico_path = os.path.join(OUT_DIR, "app.ico")
    write_ico(frames, ico_path)

    for s in (256, 48, 32, 16):
        previews[s].save(os.path.join(OUT_DIR, f"preview_{s}.png"))

    # 预览拼图：三种尺寸放灰底上
    sheet = Image.new("RGBA", (520, 320), (52, 56, 62, 255))
    sheet.paste(previews[256], (20, 32), previews[256])
    sheet.paste(previews[48], (300, 40), previews[48])
    sheet.paste(previews[32], (300, 110), previews[32])
    sheet.paste(previews[16], (316, 160), previews[16])
    sheet.paste(previews[16].resize((64, 64), Image.Resampling.NEAREST), (300, 200), previews[16].resize((64, 64), Image.Resampling.NEAREST))
    sheet.save(os.path.join(OUT_DIR, "preview_sheet.png"))

    print(f"app.ico -> {os.path.getsize(ico_path)} 字节")
    with Image.open(ico_path) as ic:
        print("层级:", sorted(ic.ico.sizes()))


if __name__ == "__main__":
    main()
