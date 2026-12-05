# -*- coding: utf-8 -*-
"""裁剪交互视图。几何真相为 NormalizedCrop，_crop 只是投影缓存。"""
from typing import Optional
from PIL import Image
from ..qt_compat import *
from ..constants import *
from ..models import NormalizedCrop
from ..imaging import apply_shape_mask, qimage_to_pil

class ImageCropper(QWidget):
    """1:1 锁定比例的交互式裁剪控件。

    - 拖拽框内：移动
    - 拖拽四角/四边：等比缩放
    - 滚轮：缩放画布
    """

    cropChanged = Signal()
    cancelRequested = Signal()
    applyRequested = Signal()
    shapeRequested = Signal(str)
    lockChanged = Signal(bool)

    HANDLE_SIZE = 12
    MIN_CROP = 48.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(False)

        self._image: Optional[QImage] = None
        self._pil_cache: Optional[Image.Image] = None
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._press_pan = QPointF(0.0, 0.0)
        self._crop = QRectF()
        self._norm_crop: Optional[NormalizedCrop] = None
        self._mode: Optional[str] = None
        self._press_pos = QPointF()
        self._press_rect = QRectF()
        self._press_zoom = 1.0
        self._shape = SHAPE_SQUARE
        self._radius_percent = DEFAULT_RADIUS_PERCENT / 100.0
        self._preview_pm: Optional[QPixmap] = None
        self._preview_title = ""
        self._preview_sub = ""

        self._lock_aspect = True          # 锁定 1:1
        self._dark = True

    def set_dark(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    # ---------- 磁盘图标预览

    def show_preview(self, pixmap: Optional[QPixmap], title: str = "", subtitle: str = "") -> None:
        """切换到"当前磁盘图标"预览态（不进入裁剪）。"""
        self._image = None
        self._pil_cache = None
        self._crop = QRectF()
        self._norm_crop = None
        self._pan = QPointF(0.0, 0.0)
        self._mode = None
        self._preview_pm = pixmap
        self._preview_title = title
        self._preview_sub = subtitle
        self.update()

    # ---------- 裁剪状态存取（按磁盘记忆）

    def get_state(self) -> Optional[dict]:
        """导出当前裁剪态；norm_crop 是跨控件尺寸的几何真相。"""
        if not self.has_image():
            return None
        if self._norm_crop is None:
            self._sync_norm_from_crop()
        norm = self._norm_crop
        return {
            "image": self._image,
            "source_pil": self._source_pil(),
            "norm_crop": NormalizedCrop(
                norm.x, norm.y, norm.w, norm.h,
                norm.zoom, norm.lock_aspect,
            ) if norm is not None else None,
            "crop": QRectF(self._crop),
            "zoom": self._zoom,
            "pan": (self._pan.x(), self._pan.y()),
            "shape": self._shape,
            "radius": self._radius_percent,
            "lock_aspect": self._lock_aspect,
        }

    def set_state(self, state: dict) -> None:
        """恢复裁剪态；优先 norm_crop，旧格式 crop 自动归一化。"""
        self._image = state["image"]
        self._pil_cache = None
        self._zoom = float(state.get("zoom", 1.0))
        pan = state.get("pan") or (0.0, 0.0)
        try:
            self._pan = QPointF(float(pan[0]), float(pan[1]))
        except Exception:
            self._pan = QPointF(0.0, 0.0)
        self._shape = state.get("shape", SHAPE_SQUARE)
        self._radius_percent = float(state.get("radius", DEFAULT_RADIUS_PERCENT / 100.0))
        self._preview_pm = None

        norm = state.get("norm_crop")
        if isinstance(norm, NormalizedCrop):
            self._norm_crop = NormalizedCrop(
                norm.x, norm.y, norm.w, norm.h, norm.zoom, norm.lock_aspect
            ).clamp()
            self._lock_aspect = bool(norm.lock_aspect)
            self._project_norm_to_crop()
        else:
            self._norm_crop = None
            self._lock_aspect = bool(state.get("lock_aspect", self._lock_aspect))
            crop = state.get("crop")
            self._crop = QRectF(crop) if isinstance(crop, QRectF) else QRectF()
            if self._crop.isEmpty():
                self._reset_crop()
            else:
                self._clamp_crop()
        self.update()
        self.cropChanged.emit()

    # ---------- 形状

    def set_shape(self, shape: str, radius_percent: Optional[float] = None) -> None:
        """切换裁剪形状；圆角模式下可同步更新弧度。"""
        self._shape = shape
        if radius_percent is not None:
            self._radius_percent = max(0.0, min(0.5, float(radius_percent)))
        self.update()
        self.cropChanged.emit()

    def shape(self) -> str:
        return self._shape

    def _shape_path(self, rect: Optional[QRectF] = None) -> QPainterPath:
        """按当前形状构造裁剪区域的 QPainterPath。"""
        r = QRectF(rect if rect is not None else self._crop)
        path = QPainterPath()
        if r.isEmpty():
            return path

        if self._shape == SHAPE_CIRCLE:
            path.addEllipse(r)
        elif self._shape == SHAPE_ROUNDED:
            # 半径按短边百分比换算，与 Pillow 的圆角算法保持一致
            radius = min(r.width(), r.height()) * self._radius_percent
            radius = max(0.0, min(radius, min(r.width(), r.height()) / 2.0))
            path.addRoundedRect(r, radius, radius)
        else:
            path.addRect(r)
        return path

    # ---------- 公共接口

    def set_image(self, image: QImage) -> None:
        self._image = image
        self._pil_cache = None
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._reset_crop()
        self.update()
        self.cropChanged.emit()

    def has_image(self) -> bool:
        return self._image is not None and not self._image.isNull()

    def _source_pil(self) -> Image.Image:
        """整图 QImage→PIL 只转换一次，拖动裁剪时复用。"""
        if self._pil_cache is None:
            self._pil_cache = qimage_to_pil(self._image)
        return self._pil_cache

    def cropped_pil(self, out_size: int = 256, apply_mask: bool = True) -> Optional[Image.Image]:
        """按归一化裁剪取出区域；锁定 1:1 输出正方形，解锁保持裁剪宽高比。"""
        if not self.has_image():
            return None
        iw, ih = self._image.width(), self._image.height()
        if self._norm_crop is None:
            self._sync_norm_from_crop()
        norm = self._norm_crop
        if norm is None:
            return None
        x1, y1, x2, y2 = norm.to_pixel_box(iw, ih)
        if x2 <= x1 or y2 <= y1:
            return None

        if self._lock_aspect:
            side = min(x2 - x1, y2 - y1)
            box = (x1, y1, x1 + side, y1 + side)
            target = (out_size, out_size)
        else:
            bw, bh = x2 - x1, y2 - y1
            box = (x1, y1, x2, y2)
            if bw >= bh:
                target = (out_size, max(1, int(round(out_size * bh / bw))))
            else:
                target = (max(1, int(round(out_size * bw / bh))), out_size)

        pil = self._source_pil().crop(box)
        if pil.size != target:
            pil = pil.resize(target, Image.Resampling.LANCZOS)
        if apply_mask:
            pil = apply_shape_mask(pil, self._shape, self._radius_percent)
        return pil

    # ---------- 几何计算

    def _image_rect_for_size(self, size) -> QRectF:
        if not self.has_image():
            return QRectF()
        iw, ih = self._image.width(), self._image.height()
        pad = 16.0
        avail_w = max(1.0, size.width() - pad * 2)
        avail_h = max(1.0, size.height() - pad * 2)
        base = min(avail_w / iw, avail_h / ih)
        scale = base * self._zoom
        w = iw * scale
        h = ih * scale
        x = (size.width() - w) / 2.0 + self._pan.x()
        y = (size.height() - h) / 2.0 + self._pan.y()
        return QRectF(x, y, w, h)

    def _image_rect(self) -> QRectF:
        return self._image_rect_for_size(self.size())

    def _clamp_pan(self) -> None:
        """限制平移，避免整张图被完全拖出画布。"""
        if not self.has_image():
            self._pan = QPointF(0.0, 0.0)
            return
        keep = 24.0
        rect = self._image_rect()
        if rect.right() < keep:
            self._pan.setX(self._pan.x() + (keep - rect.right()))
        elif rect.left() > self.width() - keep:
            self._pan.setX(self._pan.x() - (rect.left() - (self.width() - keep)))
        if rect.bottom() < keep:
            self._pan.setY(self._pan.y() + (keep - rect.bottom()))
        elif rect.top() > self.height() - keep:
            self._pan.setY(self._pan.y() - (rect.top() - (self.height() - keep)))

    def _project_norm_to_crop(self) -> None:
        """把归一化裁剪投影为当前控件/缩放下的显示框。"""
        rect = self._image_rect()
        if rect.isEmpty() or self._norm_crop is None:
            return
        n = self._norm_crop
        self._crop = QRectF(
            rect.x() + n.x * rect.width(),
            rect.y() + n.y * rect.height(),
            n.w * rect.width(),
            n.h * rect.height(),
        )
        self._clamp_crop(sync_norm=False)

    def _sync_norm_from_crop(self) -> None:
        """显示框变化后只反算一次归一化坐标，作为跨尺寸真相。"""
        rect = self._image_rect()
        if rect.isEmpty() or self._crop.isEmpty():
            self._norm_crop = None
            return
        self._norm_crop = NormalizedCrop(
            (self._crop.x() - rect.x()) / rect.width(),
            (self._crop.y() - rect.y()) / rect.height(),
            self._crop.width() / rect.width(),
            self._crop.height() / rect.height(),
            self._zoom,
            self._lock_aspect,
        ).clamp()

    def is_locked(self) -> bool:
        return self._lock_aspect

    def set_lock_aspect(self, locked: bool) -> None:
        """锁定 1:1 时只能拖四角；取消锁定后可自由调宽高。"""
        if locked == self._lock_aspect:
            return
        self._lock_aspect = locked
        if locked and not self._crop.isEmpty():
            side = min(self._crop.width(), self._crop.height())
            cx, cy = self._crop.center().x(), self._crop.center().y()
            self._crop = QRectF(cx - side / 2, cy - side / 2, side, side)
        self._clamp_crop()
        self.update()
        self.lockChanged.emit(locked)
        self.cropChanged.emit()

    def _reset_crop(self) -> None:
        rect = self._image_rect()
        if rect.isEmpty():
            self._crop = QRectF()
            self._norm_crop = None
            return
        side = min(rect.width(), rect.height()) * 0.78
        self._crop = QRectF(
            rect.center().x() - side / 2,
            rect.center().y() - side / 2,
            side, side,
        )
        self._sync_norm_from_crop()

    def _clamp_crop(self, sync_norm: bool = True) -> None:
        rect = self._image_rect()
        if rect.isEmpty():
            return

        if not self._lock_aspect:
            w = min(max(self._crop.width(), min(self.MIN_CROP, rect.width())), rect.width())
            h = min(max(self._crop.height(), min(self.MIN_CROP, rect.height())), rect.height())
            x = min(max(self._crop.x(), rect.x()), rect.right() - w)
            y = min(max(self._crop.y(), rect.y()), rect.bottom() - h)
            self._crop = QRectF(x, y, w, h)
        else:
            side = min(self._crop.width(), rect.width(), rect.height())
            side = max(min(self.MIN_CROP, min(rect.width(), rect.height())), side)
            x = min(max(self._crop.x(), rect.x()), rect.right() - side)
            y = min(max(self._crop.y(), rect.y()), rect.bottom() - side)
            self._crop = QRectF(x, y, side, side)
        if sync_norm:
            self._sync_norm_from_crop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.has_image():
            if self._norm_crop is None:
                self._sync_norm_from_crop()
            self._project_norm_to_crop()
            self.update()
            self.cropChanged.emit()

    # ---------- 命中测试

    def _handles(self) -> dict:
        r = self._crop
        cx, cy = r.center().x(), r.center().y()
        handles = {
            "tl": QPointF(r.left(), r.top()),
            "tr": QPointF(r.right(), r.top()),
            "bl": QPointF(r.left(), r.bottom()),
            "br": QPointF(r.right(), r.bottom()),
        }
        if not self._lock_aspect:
            handles.update({
                "t": QPointF(cx, r.top()),
                "b": QPointF(cx, r.bottom()),
                "l": QPointF(r.left(), cy),
                "r": QPointF(r.right(), cy),
            })
        return handles

    def _hit_test(self, pos: QPointF) -> Optional[str]:
        if self._crop.isEmpty():
            return None
        h = self.HANDLE_SIZE
        for name, pt in self._handles().items():
            if abs(pos.x() - pt.x()) <= h and abs(pos.y() - pt.y()) <= h:
                return name
        if self._crop.contains(pos):
            return "move"
        return None

    def _cursor_for(self, mode: Optional[str]) -> QCursor:
        if mode in ("tl", "br"):
            return QCursor(Qt.CursorShape.SizeFDiagCursor)
        if mode in ("tr", "bl"):
            return QCursor(Qt.CursorShape.SizeBDiagCursor)
        if mode in ("t", "b"):
            return QCursor(Qt.CursorShape.SizeVerCursor)
        if mode in ("l", "r"):
            return QCursor(Qt.CursorShape.SizeHorCursor)
        if mode == "move":
            return QCursor(Qt.CursorShape.SizeAllCursor)
        return QCursor(Qt.CursorShape.ArrowCursor)

    # ---------- 绘制

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # 棋盘背景
        self._paint_checkerboard(painter)

        if not self.has_image():
            if self._preview_pm is not None and not self._preview_pm.isNull():
                self._paint_drive_preview(painter)
            else:
                self._paint_empty_state(painter)
            painter.end()
            return

        rect = self._image_rect()
        painter.drawImage(rect, self._image)

        if self._crop.isEmpty():
            painter.end()
            return

        # 半透明遮罩：按当前形状动态挖空（矩形 / 圆角矩形 / 正圆）
        shape_path = self._shape_path()
        outer = QPainterPath()
        outer.addRect(QRectF(self.rect()))
        painter.fillPath(outer.subtracted(shape_path), QColor(0, 0, 0, 140))

        # 形状边框
        pen = QPen(QColor(255, 255, 255, 235), 1.6)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape_path)

        # 九宫格辅助线（裁剪到形状内部，圆形模式下不会画出边界）
        painter.save()
        painter.setClipPath(shape_path)
        pen.setColor(QColor(255, 255, 255, 80))
        pen.setWidthF(1.0)
        painter.setPen(pen)
        r = self._crop
        for i in (1, 2):
            x = r.left() + r.width() * i / 3.0
            y = r.top() + r.height() * i / 3.0
            painter.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            painter.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        painter.restore()

        # 角点/边点手柄
        painter.setPen(QPen(QColor(255, 255, 255, 235), 1.0))
        painter.setBrush(QColor(255, 255, 255, 235))
        s = 8.0
        for name, pt in self._handles().items():
            if name in ("tl", "tr", "bl", "br"):
                painter.drawRect(QRectF(pt.x() - s / 2, pt.y() - s / 2, s, s))
            else:
                painter.setBrush(QColor(255, 255, 255, 150))
                painter.drawEllipse(pt, 3.2, 3.2)
                painter.setBrush(QColor(255, 255, 255, 235))

        painter.end()

    def _paint_checkerboard(self, painter: QPainter) -> None:
        cell = 12
        if self._dark:
            c1, c2 = QColor(42, 44, 50), QColor(50, 52, 58)
        else:
            c1, c2 = QColor(240, 242, 245), QColor(228, 231, 236)
        key = (cell, self._dark)
        if getattr(self, "_checker_key", None) != key:
            tile = QPixmap(cell * 2, cell * 2)
            tile.fill(c1)
            tp = QPainter(tile)
            tp.fillRect(cell, 0, cell, cell, c2)
            tp.fillRect(0, cell, cell, cell, c2)
            tp.end()
            self._checker_tile = tile
            self._checker_key = key
        painter.fillRect(self.rect(), QBrush(self._checker_tile))

    def _paint_drive_preview(self, painter: QPainter) -> None:
        """预览态：居中显示该磁盘当前图标 + 状态说明。"""
        area = QRectF(self.rect()).adjusted(44, 30, -44, -56)
        if area.width() < 120 or area.height() < 120:
            return

        pm = self._preview_pm
        side = min(area.width(), area.height()) * 0.56
        scaled = pm.scaled(
            int(side), int(side),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = int(area.center().x() - scaled.width() / 2)
        y = int(area.center().y() - scaled.height() / 2 - 12)
        painter.drawPixmap(x, y, scaled)

        font = QFont(painter.font())
        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(226, 230, 236) if self._dark else QColor(32, 36, 42))
        painter.drawText(
            QRectF(area.x(), y + scaled.height() + 20, area.width(), 26),
            Qt.AlignmentFlag.AlignCenter, self._preview_title,
        )

        font.setPointSize(9)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(138, 144, 154) if self._dark else QColor(110, 116, 126))
        painter.drawText(
            QRectF(area.x(), y + scaled.height() + 46, area.width(), 24),
            Qt.AlignmentFlag.AlignCenter, self._preview_sub,
        )

    def _paint_empty_state(self, painter: QPainter) -> None:
        """未选磁盘、也没有图片时的引导界面。"""
        area = QRectF(self.rect()).adjusted(36, 36, -36, -36)
        if area.width() < 120 or area.height() < 110:
            return

        if self._dark:
            dash_c, ring_c = QColor(92, 97, 107), QColor(120, 126, 136)
            t1, t2 = QColor(168, 174, 184), QColor(128, 134, 144)
        else:
            dash_c, ring_c = QColor(182, 188, 198), QColor(150, 156, 166)
            t1, t2 = QColor(96, 102, 112), QColor(132, 138, 148)

        pen = QPen(dash_c, 1.4, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(area, 16, 16)

        center = area.center()
        radius = 30.0
        painter.setPen(QPen(ring_c, 1.6))
        painter.drawEllipse(center, radius, radius)

        painter.setPen(QPen(ring_c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(center.x(), center.y() + 10), QPointF(center.x(), center.y() - 8))
        painter.drawLine(QPointF(center.x(), center.y() - 8), QPointF(center.x() - 7, center.y() - 1))
        painter.drawLine(QPointF(center.x(), center.y() - 8), QPointF(center.x() + 7, center.y() - 1))

        font = QFont(painter.font())
        font.setPointSize(11)
        painter.setFont(font)
        painter.setPen(t1)
        painter.drawText(
            QRectF(area.x(), center.y() + 44, area.width(), 26),
            Qt.AlignmentFlag.AlignCenter, "把图片拖到这里",
        )

        font.setPointSize(9)
        painter.setFont(font)
        painter.setPen(t2)
        painter.drawText(
            QRectF(area.x(), center.y() + 70, area.width(), 24),
            Qt.AlignmentFlag.AlignCenter, "或点击上方「选择图片」",
        )

    # ---------- 交互

    def mousePressEvent(self, event):
        if not self.has_image():
            return
        self.setFocus()
        pos = event.position() if hasattr(event, "position") else QPointF(event.pos())
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._mode = "pan"
            self._press_pos = pos
            self._press_pan = QPointF(self._pan)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        mode = self._hit_test(pos)
        if mode is None:
            return
        self._mode = mode
        self._press_pos = pos
        self._press_rect = QRectF(self._crop)
        self.setCursor(self._cursor_for(mode))
        event.accept()

    def mouseMoveEvent(self, event):
        if not self.has_image():
            return
        pos = event.position() if hasattr(event, "position") else QPointF(event.pos())

        if self._mode == "pan":
            self._pan = QPointF(
                self._press_pan.x() + pos.x() - self._press_pos.x(),
                self._press_pan.y() + pos.y() - self._press_pos.y(),
            )
            self._clamp_pan()
            self._project_norm_to_crop()
            self.update()
            self.cropChanged.emit()
            event.accept()
            return

        if self._mode is None:
            self.setCursor(self._cursor_for(self._hit_test(pos)))
            return

        rect = self._image_rect()
        if rect.isEmpty():
            return

        dx = pos.x() - self._press_pos.x()
        dy = pos.y() - self._press_pos.y()

        if self._mode == "move":
            new_x = self._press_rect.x() + dx
            new_y = self._press_rect.y() + dy
            self._crop = QRectF(new_x, new_y, self._press_rect.width(), self._press_rect.height())
        else:
            self._resize_crop(self._mode, dx, dy, rect, event.modifiers())

        self._clamp_crop()
        self.update()
        self.cropChanged.emit()
        event.accept()

    def _resize_crop(self, mode: str, dx: float, dy: float, bound: QRectF,
                     mods=None) -> None:
        """按修饰键决定缩放锚点。

        Alt  ：以裁剪框中心为锚点对称缩放（居中缩放）
        Ctrl ：对被拖动的轴做对向同步（左右或上下成对变化）
        Shift：拖角时保持正方形
        默认 ：只移动被拖的那条边，对侧不动；到达图片边界即停
        """
        if mods is None:
            mods = Qt.KeyboardModifier.NoModifier
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        r = self._press_rect
        cx, cy = r.center().x(), r.center().y()
        left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
        min_side = min(self.MIN_CROP, min(bound.width(), bound.height()))

        if alt or ctrl:
            if "l" in mode:
                half_w = cx - (r.left() + dx)
            elif "r" in mode:
                half_w = (r.right() + dx) - cx
            else:
                half_w = r.width() / 2.0
            if "t" in mode:
                half_h = cy - (r.top() + dy)
            elif "b" in mode:
                half_h = (r.bottom() + dy) - cy
            else:
                half_h = r.height() / 2.0

            keep_square = self._lock_aspect or (
                shift and ("l" in mode or "r" in mode) and ("t" in mode or "b" in mode)
            )
            if keep_square:
                side = max(abs(half_w), abs(half_h), min_side / 2.0)
                half_w = half_h = side

            half_w = max(min_side / 2.0, abs(half_w))
            half_h = max(min_side / 2.0, abs(half_h))
            # 到边界即停，另一侧保持对称内收
            half_w = min(half_w, cx - bound.left(), bound.right() - cx)
            half_h = min(half_h, cy - bound.top(), bound.bottom() - cy)
            if keep_square:
                side = min(half_w, half_h)
                half_w = half_h = side

            self._crop = QRectF(cx - half_w, cy - half_h, half_w * 2, half_h * 2)
            return

        # 默认：只动被拖的边
        if "l" in mode:
            left = r.left() + dx
        if "r" in mode:
            right = r.right() + dx
        if "t" in mode:
            top = r.top() + dy
        if "b" in mode:
            bottom = r.bottom() + dy

        is_corner = ("l" in mode or "r" in mode) and ("t" in mode or "b" in mode)
        if (self._lock_aspect or shift) and is_corner:
            # 拖角保持正方形：以对角为锚，先按位移算边长，再按可用空间等比收小
            side_w = (r.right() - left) if "l" in mode else (right - r.left())
            side_h = (r.bottom() - top) if "t" in mode else (bottom - r.top())
            side = max(min_side, abs(side_w), abs(side_h))

            if "l" in mode:
                anchor_x, max_w = r.right(), r.right() - bound.left()
            else:
                anchor_x, max_w = r.left(), bound.right() - r.left()
            if "t" in mode:
                anchor_y, max_h = r.bottom(), r.bottom() - bound.top()
            else:
                anchor_y, max_h = r.top(), bound.bottom() - r.top()

            # 关键：按最小可用空间收小，保证收边后仍是正方形
            side = min(side, max_w, max_h)
            side = max(min_side, side)

            if "l" in mode:
                left, right = anchor_x - side, anchor_x
            else:
                left, right = anchor_x, anchor_x + side
            if "t" in mode:
                top, bottom = anchor_y - side, anchor_y
            else:
                top, bottom = anchor_y, anchor_y + side


        # 逐边夹取：到边缘就停，绝不推动对侧
        if "l" in mode:
            left = max(left, bound.left())
            left = min(left, right - min_side)
        if "r" in mode:
            right = min(right, bound.right())
            right = max(right, left + min_side)
        if "t" in mode:
            top = max(top, bound.top())
            top = min(top, bottom - min_side)
        if "b" in mode:
            bottom = min(bottom, bound.bottom())
            bottom = max(bottom, top + min_side)

        self._crop = QRectF(left, top, max(1.0, right - left), max(1.0, bottom - top))

    def mouseReleaseEvent(self, event):
        if self._mode is not None:
            self._mode = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        event.accept()

    # ---------- 键盘

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()

        if key == Qt.Key.Key_Escape:
            self.cancelRequested.emit()
            event.accept()
            return

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.applyRequested.emit()
            event.accept()
            return

        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            if not self.has_image() or self._crop.isEmpty():
                super().keyPressEvent(event)
                return
            step = 10.0 if mods & Qt.KeyboardModifier.ShiftModifier else 1.0
            dx = -step if key == Qt.Key.Key_Left else step if key == Qt.Key.Key_Right else 0.0
            dy = -step if key == Qt.Key.Key_Up else step if key == Qt.Key.Key_Down else 0.0
            crop = QRectF(self._crop)
            crop.translate(dx, dy)
            self._crop = crop
            self._clamp_crop()
            self.update()
            self.cropChanged.emit()
            event.accept()
            return

        if not (mods & Qt.KeyboardModifier.ControlModifier):
            shape_map = {
                Qt.Key.Key_1: SHAPE_SQUARE,
                Qt.Key.Key_2: SHAPE_ROUNDED,
                Qt.Key.Key_3: SHAPE_CIRCLE,
            }
            if key in shape_map:
                self.shapeRequested.emit(shape_map[key])
                event.accept()
                return

        super().keyPressEvent(event)

    def wheelEvent(self, event):
        if not self.has_image():
            return
        delta = event.angleDelta().y()
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        # Windows Qt 会把 Alt+垂直滚轮折成水平角增量（x=±120, y=0）。
        if delta == 0:
            delta = event.angleDelta().x()
        if delta == 0:
            pixel = event.pixelDelta()
            delta = pixel.y() or pixel.x()
        if delta == 0:
            return
        factor = 1.1 if delta > 0 else 1 / 1.1
        new_zoom = max(0.4, min(8.0, self._zoom * factor))
        if abs(new_zoom - self._zoom) < 1e-6:
            return

        pos = event.position() if hasattr(event, "position") else QPointF(event.pos())
        old_rect = self._image_rect()
        u = v = 0.5
        if not old_rect.isEmpty():
            u = (pos.x() - old_rect.x()) / old_rect.width()
            v = (pos.y() - old_rect.y()) / old_rect.height()

        ratio = new_zoom / self._zoom
        self._zoom = new_zoom
        if alt and not old_rect.isEmpty():
            # Alt+滚轮：保持光标下的原图点不动（PS 指哪缩哪）
            iw, ih = self._image.width(), self._image.height()
            pad = 16.0
            base = min(max(1.0, self.width() - pad * 2) / iw,
                       max(1.0, self.height() - pad * 2) / ih)
            nw = iw * base * new_zoom
            nh = ih * base * new_zoom
            self._pan = QPointF(
                pos.x() - u * nw - (self.width() - nw) / 2.0,
                pos.y() - v * nh - (self.height() - nh) / 2.0,
            )
        else:
            # 普通滚轮：以控件中心为锚点，pan 按比例收拢回居中
            self._pan = QPointF(self._pan.x() * ratio, self._pan.y() * ratio)
            if new_zoom <= 1.0:
                self._pan = QPointF(self._pan.x() * 0.5, self._pan.y() * 0.5)
        self._clamp_pan()

        if self._norm_crop is not None:
            # 归一化框是跨缩放真相：只同步 zoom 后重新投影，
            # 避免缩小到 MIN_CROP 下限时反算把 _norm_crop 永久撑大。
            self._norm_crop.zoom = new_zoom
            self._project_norm_to_crop()
        else:
            self._clamp_crop()
        self.update()
        self.cropChanged.emit()
        event.accept()
