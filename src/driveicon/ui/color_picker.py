# -*- coding: utf-8 -*-
"""自定义 HSV 取色器、A 通道和全屏吸管。"""
from ..qt_compat import *

class ColorSquare(QWidget):
    """HSV 色块：横向饱和度、纵向明度，支持拖动十字实时取色。"""

    colorChanged = Signal(QColor)

    def __init__(self, color: QColor, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._hue = 0.0
        self._sat = 1.0
        self._val = 1.0
        self._alpha = 255
        self._image = None
        self._image_hue = None
        self.set_color(color, emit=False)

    def color(self) -> QColor:
        return QColor.fromHsvF(
            max(0.0, min(1.0, self._hue)),
            max(0.0, min(1.0, self._sat)),
            max(0.0, min(1.0, self._val)),
            max(0.0, min(1.0, self._alpha / 255.0)),
        )

    def set_color(self, color: QColor, emit: bool = False) -> None:
        h, s, v, a = color.getHsvF()
        if h >= 0:
            self._hue = h
        self._sat = max(0.0, min(1.0, s))
        self._val = max(0.0, min(1.0, v))
        self._alpha = max(0, min(255, color.alpha()))
        self._rebuild_if_needed()
        self.update()
        if emit:
            self.colorChanged.emit(self.color())

    def set_hue(self, hue_deg: float, emit: bool = True) -> None:
        self._hue = max(0.0, min(1.0, hue_deg / 359.0))
        self._rebuild_if_needed()
        self.update()
        if emit:
            self.colorChanged.emit(self.color())

    def set_alpha_value(self, alpha: int) -> None:
        self._alpha = max(0, min(255, int(alpha)))
        self.update()
        self.colorChanged.emit(self.color())

    def _rebuild_if_needed(self) -> None:
        if self._image is not None and self._image_hue == self._hue:
            return
        img = QImage(256, 256, QImage.Format.Format_RGB32)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        horizontal = QLinearGradient(0, 0, 256, 0)
        horizontal.setColorAt(0.0, QColor.fromHsvF(self._hue, 0.0, 1.0))
        horizontal.setColorAt(1.0, QColor.fromHsvF(self._hue, 1.0, 1.0))
        painter.fillRect(img.rect(), QBrush(horizontal))
        vertical = QLinearGradient(0, 0, 0, 256)
        vertical.setColorAt(0.0, QColor(0, 0, 0, 0))
        vertical.setColorAt(1.0, QColor(0, 0, 0, 255))
        painter.fillRect(img.rect(), QBrush(vertical))
        painter.end()
        self._image = img
        self._image_hue = self._hue

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        target = self.rect().adjusted(1, 1, -1, -1)
        if self._image is not None:
            painter.drawImage(target, self._image)
        painter.setPen(QPen(QColor(255, 255, 255, 220), 3))
        x = target.left() + self._sat * max(1, target.width() - 1)
        y = target.top() + (1.0 - self._val) * max(1, target.height() - 1)
        painter.drawEllipse(QPointF(x, y), 7, 7)
        painter.setPen(QPen(QColor(0, 0, 0, 180), 1))
        painter.drawEllipse(QPointF(x, y), 8, 8)
        painter.end()

    def _pick_at(self, pos) -> None:
        target = self.rect().adjusted(1, 1, -1, -1)
        if target.width() <= 1 or target.height() <= 1:
            return
        self._sat = max(0.0, min(1.0, (pos.x() - target.left()) / target.width()))
        self._val = 1.0 - max(0.0, min(1.0, (pos.y() - target.top()) / target.height()))
        self.update()
        self.colorChanged.emit(self.color())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self._pick_at(event.position())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick_at(event.position())
            event.accept()
            return
        super().mouseMoveEvent(event)


class ScreenColorPicker(QWidget):
    """全屏吸管：鼠标在桌面移动时实时预览颜色，点击确认。

    多屏时把每块屏幕的截图按逻辑几何拼成虚拟桌面，采样按所在屏幕映射，
    兼容不同 DPI 缩放（截图是物理像素，几何是逻辑坐标）。
    """

    colorPreviewChanged = Signal(QColor)
    colorSelected = Signal(QColor)
    cancelled = Signal()

    @staticmethod
    def _collect_screens():
        try:
            screens = list(QGuiApplication.screens())
        except Exception:
            screens = []
        target = None
        if hasattr(QGuiApplication, "screenAt"):
            try:
                target = QGuiApplication.screenAt(QCursor.pos())
            except Exception:
                target = None
        if target is None:
            target = QGuiApplication.primaryScreen()
        # 测试桩的假屏幕不在真实 screens() 列表中，退化为单屏。
        if target is not None and target not in screens:
            return [target]
        if not screens and target is not None:
            return [target]
        return screens

    def __init__(self):
        super().__init__(None)
        self._screens = self._collect_screens()
        self._screen = self._screens[0] if self._screens else None
        self._captures = []
        virtual = QRect()
        for screen in self._screens:
            if screen is None:
                continue
            geom = QRect(screen.geometry())
            try:
                pixmap = screen.grabWindow(0)
            except Exception:
                pixmap = QPixmap()
            if pixmap.isNull():
                continue
            self._captures.append((geom, pixmap, pixmap.toImage()))
            virtual = QRect(geom) if virtual.isNull() else virtual.united(geom)
        if virtual.isNull():
            virtual = QRect(0, 0, 1, 1)

        self._virtual_rect = virtual
        first = self._captures[0] if self._captures else (QRect(), QPixmap(), QImage())
        self._pixmap = first[1]
        self._image = first[2]
        self._pixmap_origin = QPoint(first[0].x(), first[0].y())

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(virtual)
        self._pos = self.mapFromGlobal(QCursor.pos())
        if not self.rect().contains(self._pos):
            self._pos = self.rect().center()
        self._current = QColor()
        self._done = False
        self._sample(self._pos, emit=False)

    def _capture_at(self, global_pos: QPoint):
        """返回 (几何, 图像, 逻辑局部坐标)；找不到则用首块屏幕。"""
        for geom, _pixmap, image in self._captures:
            if geom.contains(global_pos) and not image.isNull():
                local = QPoint(global_pos.x() - geom.x(), global_pos.y() - geom.y())
                return geom, image, local
        if self._captures:
            geom, _pixmap, image = self._captures[0]
            local = QPoint(global_pos.x() - geom.x(), global_pos.y() - geom.y())
            return geom, image, local
        return QRect(), QImage(), QPoint()

    def _sample(self, pos, emit: bool = True) -> None:
        if not self._captures:
            return
        if self.width() <= 0 or self.height() <= 0:
            return
        global_pos = self.mapToGlobal(
            QPoint(int(pos.x()), int(pos.y()))
        )
        geom, image, local = self._capture_at(global_pos)
        if image.isNull() or geom.width() <= 0 or geom.height() <= 0:
            return
        ix = int(max(0, min(image.width() - 1,
                            local.x() / max(1, geom.width() - 1)
                            * (image.width() - 1))))
        iy = int(max(0, min(image.height() - 1,
                            local.y() / max(1, geom.height() - 1)
                            * (image.height() - 1))))
        self._image = image
        self._current = image.pixelColor(ix, iy)
        if emit:
            self.colorPreviewChanged.emit(QColor(self._current))

    def showEvent(self, event):
        super().showEvent(event)
        self.setFocus()
        self.raise_()
        self.activateWindow()
        # 全屏不透明覆盖层 + 鼠标/键盘捕获，避免快速甩动时事件穿透到桌面。
        try:
            self.grabMouse()
        except Exception:
            pass
        try:
            self.grabKeyboard()
        except Exception:
            pass

    def _release_grabs(self) -> None:
        try:
            if QWidget.mouseGrabber() is self:
                self.releaseMouse()
        except Exception:
            pass
        try:
            if QWidget.keyboardGrabber() is self:
                self.releaseKeyboard()
        except Exception:
            pass

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        self._pos = pos
        self._sample(pos)
        self.update()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._done = True
            self.colorSelected.emit(QColor(self._current))
            self.close()
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._done = True
            self.colorSelected.emit(QColor(self._current))
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def _cancel(self) -> None:
        self._done = True
        self.cancelled.emit()
        self.close()

    def closeEvent(self, event):
        self._release_grabs()
        if not self._done:
            self._done = True
            self.cancelled.emit()
        super().closeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._captures:
            painter.fillRect(self.rect(), QColor(0, 0, 0))
        for geom, pixmap, image in self._captures:
            if pixmap.isNull() or image.isNull():
                continue
            target = QRect(
                geom.x() - self._virtual_rect.x(),
                geom.y() - self._virtual_rect.y(),
                geom.width(), geom.height(),
            )
            painter.drawPixmap(target, pixmap)
        x, y = self._pos.x(), self._pos.y()
        painter.setPen(QPen(QColor(255, 255, 255, 220), 1))
        painter.drawLine(0, y, self.width(), y)
        painter.drawLine(x, 0, x, self.height())
        painter.setPen(QPen(QColor(0, 0, 0, 160), 1, Qt.PenStyle.DashLine))
        painter.drawLine(0, y + 1, self.width(), y + 1)
        painter.drawLine(x + 1, 0, x + 1, self.height())

        if not self._captures and self._image.isNull():
            painter.end()
            return
        geom, image, local = self._capture_at(self.mapToGlobal(QPoint(self._pos)))
        if not image.isNull() and geom.width() > 0 and geom.height() > 0:
            ix = int(max(0, min(image.width() - 1,
                                local.x() / max(1, geom.width() - 1)
                                * (image.width() - 1))))
            iy = int(max(0, min(image.height() - 1,
                                local.y() / max(1, geom.height() - 1)
                                * (image.height() - 1))))
            src = 15
            sx = max(0, min(image.width() - src, ix - src // 2))
            sy = max(0, min(image.height() - src, iy - src // 2))
            patch = image.copy(sx, sy, src, src)
            box = 116
            bx = x + 22 if x + 22 + box < self.width() else x - 22 - box
            by = y + 22 if y + 22 + box < self.height() else y - 22 - box
            painter.drawImage(QRect(bx, by, box, box), patch)
            painter.setPen(QPen(QColor(30, 30, 30, 230), 2))
            painter.drawRect(QRect(bx, by, box, box))
            painter.setPen(QPen(QColor(255, 255, 255, 230), 1))
            painter.drawRect(QRect(bx, by, box, box).adjusted(2, 2, -2, -2))
            painter.fillRect(QRect(bx, by + box + 6, box, 24), QColor(0, 0, 0, 170))
            painter.setPen(QColor(255, 255, 255, 240))
            painter.drawText(
                QRect(bx, by + box + 6, box, 24),
                Qt.AlignmentFlag.AlignCenter,
                self._current.name().upper(),
            )
        painter.end()


class ColorPickerDialog(QDialog):
    """带实时预览、透明度长条和桌面吸管的描边取色器。"""

    colorPreviewChanged = Signal(QColor)

    def showEvent(self, event):
        super().showEvent(event)
        try:
            from .dialogs import apply_dialog_titlebar
            apply_dialog_titlebar(self)
        except Exception:
            pass

    def __init__(self, color: QColor, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择描边颜色")
        self.setModal(True)
        self.setMinimumWidth(460)
        self._color = QColor(color)
        self._screen_backup = QColor(color)
        h, _s, _v, _a = self._color.getHsvF()
        self._hue_cache = int(round(h * 359)) if h >= 0 else 0
        self._picker = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.square = ColorSquare(self._color, self)
        self.square.colorChanged.connect(self._on_square_changed)
        layout.addWidget(self.square, 1)

        hue_row = QHBoxLayout()
        hue_row.addWidget(QLabel("色相"))
        self.slider_hue = QSlider(Qt.Orientation.Horizontal)
        self.slider_hue.setRange(0, 359)
        self.slider_hue.valueChanged.connect(self._on_hue_changed)
        hue_row.addWidget(self.slider_hue, 1)
        layout.addLayout(hue_row)

        alpha_row = QHBoxLayout()
        alpha_row.addWidget(QLabel("透明度 A"))
        self.slider_alpha = QSlider(Qt.Orientation.Horizontal)
        self.slider_alpha.setRange(0, 255)
        self.slider_alpha.valueChanged.connect(self._on_alpha_changed)
        alpha_row.addWidget(self.slider_alpha, 1)
        self.lbl_alpha = QLabel("255 · 100%")
        self.lbl_alpha.setFixedWidth(86)
        alpha_row.addWidget(self.lbl_alpha)
        layout.addLayout(alpha_row)

        info_row = QHBoxLayout()
        self.swatch = QLabel()
        self.swatch.setFixedSize(52, 28)
        self.swatch.setStyleSheet("border: 1px solid #b8bec8; border-radius: 6px;")
        info_row.addWidget(self.swatch)
        self.lbl_hex = QLabel()
        info_row.addWidget(self.lbl_hex)
        info_row.addStretch(1)
        layout.addLayout(info_row)

        palette = QGridLayout()
        palette.setSpacing(4)
        basic = (
            "#000000", "#ffffff", "#d32f2f", "#f57c00", "#fbc02d", "#388e3c",
            "#1976d2", "#7b1fa2", "#c2185b", "#795548", "#607d8b", "#9e9e9e",
        )
        for i, name in enumerate(basic):
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            btn.setStyleSheet(
                f"background: {name}; border: 1px solid #b8bec8; border-radius: 4px;"
            )
            btn.clicked.connect(lambda _=False, c=name: self.set_color(QColor(c)))
            palette.addWidget(btn, i // 6, i % 6)
        layout.addLayout(palette)

        screen_row = QHBoxLayout()
        self.btn_screen = QPushButton("拾取屏幕颜色")
        self.btn_screen.clicked.connect(self._pick_screen)
        screen_row.addWidget(self.btn_screen)
        screen_row.addStretch(1)
        layout.addLayout(screen_row)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        button_row.addWidget(btn_cancel)
        btn_ok = QPushButton("确定")
        btn_ok.setObjectName("Primary")
        btn_ok.clicked.connect(self.accept)
        button_row.addWidget(btn_ok)
        layout.addLayout(button_row)

        self._sync_controls()

    def color(self) -> QColor:
        return QColor(self._color)

    def set_color(self, color: QColor, emit: bool = True) -> None:
        self._color = QColor(color)
        self._sync_controls()
        if emit:
            self._emit_preview()

    def _sync_controls(self) -> None:
        h, s, v, a = self._color.getHsvF()
        if h >= 0:
            self._hue_cache = int(round(h * 359))
        for slider, value in (
            (self.slider_hue, self._hue_cache),
            (self.slider_alpha, self._color.alpha()),
        ):
            slider.blockSignals(True)
            slider.setValue(max(slider.minimum(), min(slider.maximum(), value)))
            slider.blockSignals(False)
        self.square.set_color(self._color, emit=False)
        self.lbl_alpha.setText(f"{self._color.alpha()} · {round(self._color.alpha() / 2.55)}%")
        self.lbl_hex.setText(self._color.name().upper())
        self.swatch.setStyleSheet(
            f"background: rgba({self._color.red()}, {self._color.green()}, "
            f"{self._color.blue()}, {self._color.alpha()}); "
            "border: 1px solid #b8bec8; border-radius: 6px;"
        )

    def _emit_preview(self) -> None:
        self.colorPreviewChanged.emit(QColor(self._color))

    def _on_square_changed(self, color: QColor) -> None:
        self._color = QColor(color)
        self._sync_controls()
        self._emit_preview()

    def _on_hue_changed(self, value: int) -> None:
        self._hue_cache = value
        # 纯白/纯黑时 Qt 会返回 h=-1；先强制更新色块梯度，避免滑块被同步回 0。
        self.square.set_hue(value, emit=False)
        c = QColor(self._color)
        c.setHsv(value, c.saturation(), c.value(), c.alpha())
        self._color = c
        self._sync_controls()
        self._emit_preview()

    def _on_alpha_changed(self, value: int) -> None:
        c = QColor(self._color)
        c.setAlpha(value)
        self._color = c
        self._sync_controls()
        self._emit_preview()

    def _pick_screen(self) -> None:
        self._screen_backup = QColor(self._color)
        self.hide()
        self._picker = ScreenColorPicker()
        self._picker.colorPreviewChanged.connect(self._on_screen_preview)
        self._picker.colorSelected.connect(self._on_screen_selected)
        self._picker.cancelled.connect(self._on_screen_cancelled)
        QTimer.singleShot(0, self._picker.show)

    def _on_screen_preview(self, color: QColor) -> None:
        c = QColor(color)
        c.setAlpha(self._screen_backup.alpha())
        self._color = c
        self._sync_controls()
        self._emit_preview()

    def _on_screen_selected(self, color: QColor) -> None:
        self._on_screen_preview(color)
        self._restore_after_picker()

    def _on_screen_cancelled(self) -> None:
        self._color = QColor(self._screen_backup)
        self._sync_controls()
        self._emit_preview()
        self._restore_after_picker()

    def _restore_after_picker(self) -> None:
        picker = self._picker
        self._picker = None
        if picker is not None:
            picker.deleteLater()
        self.show()
        self.raise_()
        self.activateWindow()
