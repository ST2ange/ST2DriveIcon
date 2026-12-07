# -*- coding: utf-8 -*-
"""通用小控件：下拉框、磁盘行 delegate/list、预览框。"""
import os
from ..qt_compat import *
from ..constants import SUPPORTED_IMAGE_EXT

class FlatComboBox(QComboBox):
    """去掉系统默认箭头，自绘一个细 chevron，风格更现代。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._arrow_color = QColor(154, 160, 166)

    def set_arrow_color(self, color: QColor) -> None:
        self._arrow_color = color
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(self._arrow_color)
        pen.setWidthF(1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 15.0
        cy = self.height() / 2.0
        painter.drawLine(QPointF(cx - 4.0, cy - 2.0), QPointF(cx, cy + 2.5))
        painter.drawLine(QPointF(cx, cy + 2.5), QPointF(cx + 4.0, cy - 2.0))
        painter.end()


class DriveRowDelegate(QStyledItemDelegate):
    """磁盘列表行绘制：缩略图 + 主副标题 + 彩色胶囊 + 行内占用条。

    绘制所需的数据全部来自 item UserRole 的 meta dict，paint() 内不做磁盘 IO。
    """

    ROW_HEIGHT = 64

    def __init__(self, parent=None):
        super().__init__(parent)
        self.line_color = QColor(140, 145, 155, 60)
        self.secondary_color = QColor(150, 155, 165)
        self.dark = True
        self.accent = QColor("#4c8dff")

    def set_line_color(self, color: QColor) -> None:
        self.line_color = color

    def set_secondary_color(self, color: QColor) -> None:
        self.secondary_color = color

    def set_dark(self, dark: bool) -> None:
        self.dark = bool(dark)

    def set_accent(self, color: QColor) -> None:
        self.accent = QColor(color)

    # ---------- 胶囊配色

    def _chip_colors(self, kind: str, selected: bool):
        if selected:
            return QColor(255, 255, 255, 66), QColor(255, 255, 255, 240)
        palette = {
            "usb": (QColor(76, 141, 255, 38), QColor("#4c8dff")),
            "local": (QColor(140, 145, 155, 34), QColor("#8a9099")),
            "custom": (QColor(63, 185, 80, 42), QColor("#3fb950")),
            "system": (QColor(224, 90, 84, 44), QColor("#e05a54")),
            "pe": (QColor(240, 150, 40, 46), QColor("#f09628")),
            "readonly": (QColor(120, 126, 136, 46), QColor("#7c828c")),
            "project": (QColor(120, 110, 240, 44), QColor("#7c6ef0")),
        }
        if not self.dark:
            palette.update({
                "usb": (QColor(37, 99, 235, 30), QColor("#2563eb")),
                "local": (QColor(107, 114, 128, 26), QColor("#6b7280")),
                "custom": (QColor(26, 127, 55, 30), QColor("#1a7f37")),
                "system": (QColor(209, 55, 47, 32), QColor("#d1372f")),
                "pe": (QColor(200, 120, 20, 32), QColor("#c87814")),
                "readonly": (QColor(107, 114, 128, 30), QColor("#6b7280")),
                "project": (QColor(99, 88, 214, 30), QColor("#6358d6")),
            })
        return palette.get(kind, palette["local"])

    def _draw_chip(self, painter, x: int, y: int, height: int, text: str,
                   kind: str, selected: bool) -> int:
        bg, fg = self._chip_colors(kind, selected)
        font = QFont(painter.font())
        px = font.pixelSize()
        if px > 0:
            font.setPixelSize(max(9, px - 3))
        else:
            font.setPointSizeF(max(7.0, font.pointSizeF() - 1.5))
        font.setBold(True)
        metrics = QFontMetrics(font)
        width = metrics.horizontalAdvance(text) + 12
        rect = QRect(x, y, width, height)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(rect), height / 2.0, height / 2.0)
        painter.setFont(font)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()
        return width

    # ---------- 绘制

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = (opt.text or "").replace("\u2028", "\n").replace("\u2029", "\n")
        opt.text = ""
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        painter.save()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        painter.restore()

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        meta = index.data(Qt.ItemDataRole.UserRole) or {}
        if not isinstance(meta, dict):
            meta = {}

        rect = option.rect
        body = rect.adjusted(10, 5, -10, -5)

        # 缩略图
        thumb = meta.get("thumb")
        thumb_size = 32
        text_left = body.left()
        if isinstance(thumb, QPixmap) and not thumb.isNull():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            target = QRect(body.left(), body.top() + 2, thumb_size, thumb_size)
            painter.drawPixmap(target, thumb)
            painter.restore()
            text_left = body.left() + thumb_size + 9

        content_width = body.right() - text_left + 1
        main_font = QFont(opt.font)
        main_font.setBold(True)
        small_font = QFont(opt.font)
        px = small_font.pixelSize()
        if px > 0:
            small_font.setPixelSize(max(9, px - 3))
        else:
            small_font.setPointSizeF(max(7.0, small_font.pointSizeF() - 2.0))

        main_color = option.palette.highlightedText().color() if selected \
            else option.palette.text().color()
        chips = meta.get("chips") or []
        row1_chips = meta.get("row1_chips")
        row2_chips = meta.get("row2_chips")
        if row1_chips is None or row2_chips is None:
            row1_chips = chips[:1]
            row2_chips = chips[1:]

        # 第一行：标题 + 类型/工程胶囊
        title = meta.get("title") or text.split("\n", 1)[0]
        painter.save()
        painter.setFont(main_font)
        painter.setPen(main_color)
        chip_h = 17
        chip_gap = 5
        chip_x = text_left
        chip_widths = 0
        for kind, label in row1_chips:
            width = QFontMetrics(main_font).horizontalAdvance(label) + 12
            chip_widths += width + chip_gap
        title_width = max(40, content_width - chip_widths)
        painter.drawText(
            QRect(chip_x, body.top() - 1, title_width, 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            QFontMetrics(main_font).elidedText(
                title, Qt.TextElideMode.ElideRight, title_width
            ),
        )
        painter.restore()

        chip_x = text_left + max(
            0, min(title_width,
                   QFontMetrics(main_font).horizontalAdvance(title) + 8)
        )
        for kind, label in row1_chips:
            chip_x += self._draw_chip(
                painter, chip_x, body.top(), chip_h, label, kind, selected
            ) + chip_gap

        # 第二行：副标题 + 状态胶囊；容量文本优先完整显示，宁可少画胶囊
        row2_y = body.top() + 23
        subtitle = meta.get("subtitle") or (
            text.split("\n", 1)[1] if "\n" in text else ""
        )
        sub_metrics = QFontMetrics(small_font)
        sub_full = sub_metrics.horizontalAdvance(subtitle or "")
        available = content_width
        widths = []
        for kind, label in row2_chips:
            widths.append(sub_metrics.horizontalAdvance(label) + 12)
        keep = len(row2_chips)
        while keep > 0:
            used = sum(w + chip_gap for w in widths[:keep])
            if available - used >= sub_full + 8:
                break
            keep -= 1
        sub_width = max(40, min(available, sub_full + 2))
        painter.save()
        painter.setFont(small_font)
        painter.setPen(
            QColor(255, 255, 255, 210) if selected else self.secondary_color
        )
        if subtitle:
            painter.drawText(
                QRect(text_left, row2_y, sub_width, 18),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                subtitle,
            )
        painter.restore()

        cx = text_left + sub_width + 8
        for (kind, label), w in zip(row2_chips[:keep], widths):
            if cx + w > body.right() + 1:
                break
            cx += self._draw_chip(
                painter, cx, row2_y, chip_h, label, kind, selected
            ) + chip_gap

        # 行底占用条
        percent = meta.get("usage_percent")
        if isinstance(percent, (int, float)):
            bar_y = rect.bottom() - 9
            bar = QRect(body.left(), bar_y, body.width() - 42, 3)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            track = QColor(255, 255, 255, 46) if selected else QColor(
                self.line_color
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(track)
            painter.drawRoundedRect(QRectF(bar), 1.5, 1.5)
            if percent >= 95:
                fill = QColor("#e05a54")
            elif percent >= 85:
                fill = QColor("#f09628")
            else:
                fill = QColor(255, 255, 255, 200) if selected else self.accent
            width = int(round(bar.width() * max(0.0, min(1.0, percent / 100.0))))
            if width > 0:
                painter.setBrush(fill)
                painter.drawRoundedRect(
                    QRectF(bar.left(), bar.top(), width, bar.height()), 1.5, 1.5
                )
            painter.setPen(
                QColor(255, 255, 255, 210) if selected else self.secondary_color
            )
            font = QFont(small_font)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                QRect(bar.right() + 6, bar_y - 8, 40, 18),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{percent:.0f}%",
            )
            painter.restore()

        if selected:
            return
        model = index.model()
        if model is not None and index.row() >= model.rowCount() - 1:
            return
        painter.save()
        pen = QPen(self.line_color)
        pen.setWidth(1)
        painter.setPen(pen)
        y = rect.bottom() - 1
        painter.drawLine(rect.left() + 10, y, rect.right() - 10, y)
        painter.restore()


class DriveListWidget(QListWidget):
    """磁盘列表：支持把图片直接拖到某一行，只挂到该盘。"""

    imageDropped = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setDropIndicatorShown(True)

    @staticmethod
    def _first_image(event) -> str:
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path and os.path.splitext(path)[1].lower() in SUPPORTED_IMAGE_EXT:
                return path
        return ""

    def dragEnterEvent(self, event):
        if self._first_image(event):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if self._first_image(event):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        path = self._first_image(event)
        if not path:
            super().dropEvent(event)
            return
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        row = self.indexAt(pos).row()
        if row < 0:
            event.ignore()
            return
        self.imageDropped.emit(row, path)
        event.acceptProposedAction()


class PreviewBox(QLabel):
    """带棋盘格透明背景的预览容器，直观展示形状蒙版效果。"""

    def __init__(self, size: int, caption: str, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._size = size
        self._caption = caption
        self._pm: Optional[QPixmap] = None
        self._cell = 8
        self._dark = True

        # 按 8pt 字号实测文案宽度，避免 "32×32 · 列表视图" 这类长标题被裁掉
        self._cap_font = QFont(self.font())
        self._cap_font.setPointSize(8)
        metrics = QFontMetrics(self._cap_font)
        text_width = metrics.horizontalAdvance(caption) + 20
        box_width = max(size + 28, text_width)
        self.setFixedSize(box_width, size + 46)

    # 与 QLabel 接口保持一致，供外部调用
    def setPixmap(self, pixmap: QPixmap) -> None:  # noqa: N802
        self._pm = pixmap
        self.update()

    def clear(self) -> None:
        self._pm = None
        self.update()

    def set_dark(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        body = QRect(0, 0, self.width() - 1, self.height() - 27)

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(body), 10, 10)
        painter.save()
        painter.setClipPath(clip)
        self._paint_checkerboard(painter, body, self._cell)
        painter.restore()

        if self._pm is not None and not self._pm.isNull():
            w = self._pm.width()
            h = self._pm.height()
            x = body.x() + (body.width() - w) // 2
            y = body.y() + (body.height() - h) // 2
            painter.drawPixmap(x, y, self._pm)

        painter.setPen(QColor(140, 145, 152) if self._dark else QColor(108, 114, 124))
        painter.setFont(self._cap_font)
        painter.drawText(
            QRect(0, self.height() - 24, self.width(), 20),
            Qt.AlignmentFlag.AlignCenter, self._caption,
        )
        painter.end()

    def _paint_checkerboard(self, painter: QPainter, area: QRect, cell: int) -> None:
        if self._dark:
            light, dark = QColor(78, 82, 90), QColor(62, 66, 72)
        else:
            light, dark = QColor(250, 251, 252), QColor(232, 235, 240)
        key = (cell, self._dark)
        if getattr(self, "_checker_key", None) != key:
            tile = QPixmap(cell * 2, cell * 2)
            tile.fill(light)
            tp = QPainter(tile)
            tp.fillRect(cell, 0, cell, cell, dark)
            tp.fillRect(0, cell, cell, cell, dark)
            tp.end()
            self._checker_tile = tile
            self._checker_key = key
        painter.fillRect(area, QBrush(self._checker_tile))
