# -*- coding: utf-8 -*-
"""主题化对话框：与主界面卡片一致的圆角风格，并兼容既有测试桩。"""
from __future__ import annotations

from typing import Optional, Tuple

from ..qt_compat import *

# 导入时保存原始静态方法引用；测试 monkeypatch 后自动回退到测试桩。
_ORIG_INFO = QMessageBox.information
_ORIG_WARNING = QMessageBox.warning
_ORIG_CRITICAL = QMessageBox.critical
_ORIG_QUESTION = QMessageBox.question
_ORIG_GET_TEXT = QInputDialog.getText


def _stubbed(func, original) -> bool:
    return func is not original


def apply_dialog_titlebar(widget) -> None:
    """让自定义弹窗的 Windows 标题栏跟随主窗口主题。"""
    try:
        from .theme import THEME_DARK
        from .. import win32_api as _win32

        parent = widget.parent()
        theme = getattr(parent, "theme", None) or THEME_DARK
        dark = bool(getattr(parent, "dark", True))
        _win32.apply_titlebar_theme(
            int(widget.winId()), dark,
            theme.get("panel", ""), theme.get("text", ""),
            theme.get("border", ""),
        )
    except Exception:
        pass


class StyledMessageDialog(QDialog):
    """信息 / 警告 / 确认三合一主题化对话框。"""

    INFO = "info"
    WARNING = "warning"
    QUESTION = "question"

    def __init__(
        self,
        parent=None,
        title: str = "提示",
        text: str = "",
        kind: str = INFO,
        confirm_text: str = "确定",
        cancel_text: Optional[str] = None,
        danger: bool = False,
        default_cancel: bool = False,
    ):
        super().__init__(parent)
        self.setObjectName("StyledDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        marker = QLabel("!")
        marker.setObjectName("DialogMarker")
        marker.setFixedSize(24, 24)
        marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(marker, 0, Qt.AlignmentFlag.AlignTop)
        lbl_title = QLabel(title)
        lbl_title.setObjectName("DialogTitle")
        lbl_title.setWordWrap(True)
        header.addWidget(lbl_title, 1)
        layout.addLayout(header)

        body = QLabel(text)
        body.setObjectName("DialogBody")
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(body)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.btn_confirm = QPushButton(confirm_text)
        self.btn_confirm.setObjectName("Danger" if danger else "Primary")
        self.btn_confirm.clicked.connect(self.accept)
        row.addWidget(self.btn_confirm)
        self.btn_cancel: Optional[QPushButton] = None
        if cancel_text:
            self.btn_cancel = QPushButton(cancel_text)
            self.btn_cancel.clicked.connect(self.reject)
            row.addWidget(self.btn_cancel)
        layout.addLayout(row)

        if default_cancel and self.btn_cancel is not None:
            self.btn_cancel.setDefault(True)
            self.btn_cancel.setFocus()
        else:
            self.btn_confirm.setDefault(True)
            self.btn_confirm.setFocus()

        self._marker_kind = kind
        self._apply_marker()

    def showEvent(self, event):
        super().showEvent(event)
        apply_dialog_titlebar(self)

    def _apply_marker(self) -> None:
        colors = {
            self.INFO: ("#1976d2", "rgba(25, 118, 210, 0.14)"),
            self.WARNING: ("#e08600", "rgba(224, 134, 0, 0.16)"),
            self.QUESTION: ("#1976d2", "rgba(25, 118, 210, 0.14)"),
        }
        fg, bg = colors.get(self._marker_kind, colors[self.INFO])
        marker = self.findChild(QLabel, "DialogMarker")
        if marker is not None:
            marker.setText("?" if self._marker_kind == self.QUESTION else "!")
            marker.setStyleSheet(
                f"color: {fg}; background: {bg}; border-radius: 12px;"
                "font-size: 14px; font-weight: 700;"
            )


class StyledInputDialog(QDialog):
    """单行输入对话框（预设名称等）。"""

    def __init__(self, parent=None, title: str = "输入", label: str = "",
                 default: str = "", placeholder: str = ""):
        super().__init__(parent)
        self.setObjectName("StyledDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        lbl_title = QLabel(title)
        lbl_title.setObjectName("DialogTitle")
        layout.addWidget(lbl_title)

        if label:
            lbl_label = QLabel(label)
            lbl_label.setObjectName("DialogBody")
            layout.addWidget(lbl_label)

        self.edit = QLineEdit(default)
        self.edit.setPlaceholderText(placeholder)
        self.edit.returnPressed.connect(self._accept)
        layout.addWidget(self.edit)

        self.lbl_error = QLabel("")
        self.lbl_error.setObjectName("DialogError")
        self.lbl_error.setWordWrap(True)
        layout.addWidget(self.lbl_error)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.reject)
        row.addWidget(self.btn_cancel)
        self.btn_ok = QPushButton("确定")
        self.btn_ok.setObjectName("Primary")
        self.btn_ok.clicked.connect(self._accept)
        row.addWidget(self.btn_ok)
        layout.addLayout(row)

        self.edit.setFocus()
        self.edit.selectAll()

    def showEvent(self, event):
        super().showEvent(event)
        apply_dialog_titlebar(self)

    def _accept(self) -> None:
        if not self.edit.text().strip():
            self.lbl_error.setText("名称不能为空。")
            return
        self.lbl_error.setText("")
        self.accept()

    def text(self) -> str:
        return self.edit.text().strip()


def message_info(parent, title: str, text: str):
    if _stubbed(QMessageBox.information, _ORIG_INFO):
        return QMessageBox.information(parent, title, text)
    StyledMessageDialog(parent, title, text, StyledMessageDialog.INFO).exec()
    return QMessageBox.StandardButton.Ok


def message_warning(parent, title: str, text: str):
    if _stubbed(QMessageBox.warning, _ORIG_WARNING):
        return QMessageBox.warning(parent, title, text)
    StyledMessageDialog(
        parent, title, text, StyledMessageDialog.WARNING
    ).exec()
    return QMessageBox.StandardButton.Ok


def message_critical(parent, title: str, text: str):
    if _stubbed(QMessageBox.critical, _ORIG_CRITICAL):
        return QMessageBox.critical(parent, title, text)
    StyledMessageDialog(
        parent, title, text, StyledMessageDialog.WARNING, danger=True
    ).exec()
    return QMessageBox.StandardButton.Ok


def message_question(parent, title: str, text: str,
                     default_no: bool = True) -> QMessageBox.StandardButton:
    if _stubbed(QMessageBox.question, _ORIG_QUESTION):
        return QMessageBox.question(
            parent, title, text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No if default_no
            else QMessageBox.StandardButton.Yes,
        )
    dialog = StyledMessageDialog(
        parent, title, text, StyledMessageDialog.QUESTION,
        confirm_text="确定", cancel_text="取消", default_cancel=default_no,
    )
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return QMessageBox.StandardButton.Yes
    return QMessageBox.StandardButton.No


def input_text(parent, title: str, label: str, default: str = "",
               placeholder: str = "") -> Tuple[str, bool]:
    if _stubbed(QInputDialog.getText, _ORIG_GET_TEXT):
        value, ok = QInputDialog.getText(
            parent, title, label, QLineEdit.EchoMode.Normal, default
        )
        return value, bool(ok)
    dialog = StyledInputDialog(parent, title, label, default, placeholder)
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return dialog.text(), ok
