# -*- coding: utf-8 -*-
"""导出发图片文件的设置对话框：保存目录 + 自定义文件夹名称。"""
from __future__ import annotations

import os
from typing import Optional

from ..qt_compat import *

INVALID_NAME_CHARS = set('\\/:*?"<>|')


def validate_folder_name(name: str) -> Optional[str]:
    name = (name or "").strip()
    if not name:
        return "文件夹名称不能为空。"
    if name in (".", ".."):
        return "文件夹名称不能是 . 或 ..。"
    for ch in name:
        if ch in INVALID_NAME_CHARS:
            return f'文件夹名称不能包含字符 {ch}'
    if any(ord(ch) < 32 for ch in name):
        return "文件夹名称不能包含控制字符。"
    return None


class ExportDialog(QDialog):
    """选择导出目录与文件夹名。"""

    def showEvent(self, event):
        super().showEvent(event)
        try:
            from .dialogs import apply_dialog_titlebar
            apply_dialog_titlebar(self)
        except Exception:
            pass

    def __init__(self, parent=None, default_dir: str = "", default_name: str = "driveicon"):
        super().__init__(parent)
        self.setWindowTitle("导出图片文件")
        self.setModal(True)
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        lbl_tip = QLabel("将生成 icon.ico + 16~256 的 PNG 套装。")
        lbl_tip.setObjectName("Subtitle")
        layout.addWidget(lbl_tip)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        dir_row.addWidget(QLabel("保存目录"))
        self.edit_dir = QLineEdit(default_dir)
        self.edit_dir.setPlaceholderText("选择保存目录")
        dir_row.addWidget(self.edit_dir, 1)
        self.btn_browse = QPushButton("浏览…")
        self.btn_browse.clicked.connect(self._browse)
        dir_row.addWidget(self.btn_browse)
        layout.addLayout(dir_row)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(QLabel("文件夹名称"))
        self.edit_name = QLineEdit(default_name)
        self.edit_name.setPlaceholderText("例如 driveicon_E")
        name_row.addWidget(self.edit_name, 1)
        layout.addLayout(name_row)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.reject)
        button_row.addWidget(self.btn_cancel)
        self.btn_ok = QPushButton("导出")
        self.btn_ok.setObjectName("Primary")
        self.btn_ok.clicked.connect(self._accept)
        button_row.addWidget(self.btn_ok)
        layout.addLayout(button_row)

    def _browse(self) -> None:
        start = self.edit_dir.text().strip() or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(
            self, "选择导出目录", start, QFileDialog.Option.ShowDirsOnly
        )
        if path:
            self.edit_dir.setText(path)

    def _accept(self) -> None:
        parent = self.edit_dir.text().strip()
        if not parent:
            QMessageBox.warning(self, "导出设置", "请选择保存目录。")
            return
        if not os.path.isdir(parent):
            QMessageBox.warning(self, "导出设置", f"保存目录不存在：\n{parent}")
            return
        error = validate_folder_name(self.edit_name.text())
        if error:
            QMessageBox.warning(self, "导出设置", error)
            return
        self.accept()

    def values(self) -> tuple:
        return self.edit_dir.text().strip(), self.edit_name.text().strip()
