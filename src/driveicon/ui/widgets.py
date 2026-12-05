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
    """磁盘列表行绘制：显式画两行（标题 + 类型/容量/状态），不依赖 delegate 对 \\n 的处理。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.line_color = QColor(140, 145, 155, 60)
        self.secondary_color = QColor(150, 155, 165)

    def set_line_color(self, color: QColor) -> None:
        self.line_color = color

    def set_secondary_color(self, color: QColor) -> None:
        self.secondary_color = color

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = (opt.text or "").replace("\u2028", "\n").replace("\u2029", "\n")
        opt.text = ""
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        painter.save()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        painter.restore()

        if text:
            lines = text.split("\n", 1)
            selected = bool(option.state & QStyle.StateFlag.State_Selected)
            body = option.rect.adjusted(10, 4, -10, -2)
            first_h = max(18, body.height() // 2)
            main_font = QFont(opt.font)
            small_font = QFont(opt.font)
            px = small_font.pixelSize()
            if px > 0:
                small_font.setPixelSize(max(9, px - 3))
            else:
                small_font.setPointSizeF(max(7.0, small_font.pointSizeF() - 2.0))

            painter.save()
            painter.setFont(main_font)
            main_color = option.palette.highlightedText().color() if selected \
                else option.palette.text().color()
            painter.setPen(main_color)
            first = QFontMetrics(main_font).elidedText(
                lines[0], Qt.TextElideMode.ElideRight, body.width()
            )
            painter.drawText(
                QRect(body.left(), body.top(), body.width(), first_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, first,
            )
            if len(lines) > 1:
                painter.setFont(small_font)
                second_color = QColor(255, 255, 255, 210) if selected else self.secondary_color
                painter.setPen(second_color)
                painter.drawText(
                    QRect(body.left(), body.top() + first_h - 2, body.width(),
                          max(16, body.height() - first_h + 2)),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lines[1],
                )
            painter.restore()

        if option.state & QStyle.StateFlag.State_Selected:
            return
        model = index.model()
        if model is not None and index.row() >= model.rowCount() - 1:
            return
        painter.save()
        pen = QPen(self.line_color)
        pen.setWidth(1)
        painter.setPen(pen)
        rect = option.rect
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
