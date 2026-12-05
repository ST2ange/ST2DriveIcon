# -*- coding: utf-8 -*-
"""主题色、系统深浅色检测和 QSS。"""
from ..qt_compat import QApplication, QColor, QGuiApplication, QPalette, Qt
from ..constants import resource_path

THEME_DARK = {
    "bg": "#1b1d21",
    "panel": "#24262b",
    "panel_alt": "#2b2e34",
    "border": "#35383f",
    "text": "#e8eaed",
    "text_dim": "#9aa0a6",
    "accent": "#4c8dff",
    "accent_hover": "#5f9bff",
    "danger": "#e05a54",
    "success": "#3fb950",
    "scroll_handle": "rgba(255, 255, 255, 0.16)",
    "scroll_handle_hover": "rgba(255, 255, 255, 0.30)",
}

THEME_LIGHT = {
    "bg": "#f4f5f7",
    "panel": "#ffffff",
    "panel_alt": "#f0f1f4",
    "border": "#dcdfe4",
    "text": "#1f2328",
    "text_dim": "#6b7280",
    "accent": "#2563eb",
    "accent_hover": "#3b74f0",
    "danger": "#d1372f",
    "success": "#1a7f37",
    "scroll_handle": "rgba(60, 66, 78, 0.18)",
    "scroll_handle_hover": "rgba(60, 66, 78, 0.34)",
}


def detect_dark_mode() -> bool:
    try:
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorScheme"):
            scheme = hints.colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return True
            if scheme == Qt.ColorScheme.Light:
                return False
    except Exception:
        pass
    try:
        pal = QApplication.palette()
        return pal.color(QPalette.ColorRole.Window).lightness() < 128
    except Exception:
        return True


def build_stylesheet(t: dict) -> str:
    check_icon = resource_path("check.png").replace("\\", "/")
    return f"""
    QWidget {{
        background: {t['bg']};
        color: {t['text']};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QLabel {{
        background: transparent;
    }}
    QCheckBox {{
        background: transparent;
    }}
    QCheckBox::indicator {{
        width: 14px;
        height: 14px;
        border: 1px solid {t['border']};
        border-radius: 4px;
        background: {t['panel_alt']};
    }}
    QCheckBox::indicator:hover {{
        border-color: {t['accent']};
    }}
    QCheckBox::indicator:checked {{
        background: {t['accent']};
        border-color: {t['accent']};
        image: url("{check_icon}");
    }}
    QCheckBox::indicator:disabled {{
        background: {t['panel']};
        border-color: {t['border']};
        image: none;
    }}
    QSlider {{
        background: transparent;
    }}
    QLineEdit {{
        background: {t['panel_alt']};
        border: 1px solid {t['border']};
        border-radius: 8px;
        padding: 6px 9px;
        color: {t['text']};
        selection-background-color: {t['accent']};
    }}
    QLineEdit:focus {{
        border-color: {t['accent']};
    }}
    QScrollArea#RightScroll {{
        background: transparent;
        border: none;
    }}
    QWidget#RightViewport, QWidget#RightInner, QWidget#ActionBox {{
        background: transparent;
    }}
    QFrame#Card {{
        background: {t['panel']};
        border: 1px solid {t['border']};
        border-radius: 12px;
    }}
    QLabel#Title {{
        font-size: 19px;
        font-weight: 600;
        color: {t['text']};
    }}
    QLabel#Subtitle {{
        color: {t['text_dim']};
        font-size: 12px;
    }}
    QLabel#AuthorBadge {{
        background: rgba(76, 141, 255, 0.16);
        color: {t['accent']};
        border: 1px solid rgba(76, 141, 255, 0.38);
        border-radius: 9px;
        padding: 2px 9px;
        font-size: 11px;
    }}
    QProgressBar {{
        background: {t['panel_alt']};
        border: none;
        border-radius: 3px;
    }}
    QProgressBar::chunk {{
        background: {t['accent']};
        border-radius: 3px;
    }}
    QLabel#HintBar {{
        background: {t['panel_alt']};
        border: 1px solid {t['border']};
        border-radius: 8px;
        color: {t['text_dim']};
        font-size: 10px;
        padding: 5px 8px;
    }}
    QLabel#SectionTitle {{
        color: {t['text_dim']};
        font-size: 12px;
        font-weight: 600;
        padding-bottom: 2px;
    }}
    QListWidget {{
        background: {t['panel_alt']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        padding: 6px;
        outline: none;
    }}
    QListWidget::item {{
        padding: 8px 10px;
        border-radius: 8px;
        margin: 2px 0;
    }}
    QListWidget::item:selected {{
        background: {t['accent']};
        color: #ffffff;
    }}
    QPushButton {{
        background: {t['panel_alt']};
        border: 1px solid {t['border']};
        border-radius: 9px;
        padding: 8px 14px;
        color: {t['text']};
    }}
    QPushButton:hover {{
        border-color: {t['accent']};
    }}
    QPushButton:disabled {{
        color: {t['text_dim']};
        border-color: {t['border']};
    }}
    QPushButton#Primary {{
        background: {t['accent']};
        border: none;
        color: #ffffff;
        font-weight: 600;
        padding: 10px 18px;
    }}
    QPushButton#Primary:hover {{
        background: {t['accent_hover']};
    }}
    QPushButton#Primary:disabled {{
        background: {t['panel_alt']};
        color: {t['text_dim']};
        font-weight: 400;
    }}
    QPushButton#CompactBtn {{
        padding: 5px 10px;
        min-width: 44px;
    }}
    QDialog#StyledDialog {{
        background: {t['bg']};
    }}
    QLabel#DialogTitle {{
        font-size: 15px;
        font-weight: 600;
        color: {t['text']};
    }}
    QLabel#DialogBody {{
        color: {t['text_dim']};
        font-size: 12px;
    }}
    QLabel#DialogError {{
        color: {t['danger']};
        font-size: 12px;
    }}
    QPushButton#Segment {{
        background: transparent;
        border: 1px solid {t['border']};
        border-radius: 7px;
        padding: 5px 12px;
        color: {t['text_dim']};
    }}
    QPushButton#Segment:hover {{
        border-color: {t['accent']};
        color: {t['text']};
    }}
    QPushButton#Segment:checked {{
        background: {t['accent']};
        border-color: {t['accent']};
        color: #ffffff;
        font-weight: 600;
    }}
    QPushButton#Segment:disabled {{
        color: {t['text_dim']};
        border-color: {t['border']};
        background: transparent;
    }}
    QPushButton#Segment:checked:disabled {{
        background: {t['panel_alt']};
        border-color: {t['border']};
        color: {t['text_dim']};
        font-weight: 400;
    }}
    QSlider::groove:horizontal {{
        height: 4px;
        background: {t['border']};
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{
        background: {t['accent']};
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal:disabled {{
        background: {t['border']};
    }}
    QSlider::groove:horizontal:disabled {{
        background: {t['panel_alt']};
    }}
    QSlider::handle:horizontal {{
        background: {t['text']};
        width: 13px;
        height: 13px;
        margin: -5px 0;
        border-radius: 6px;
    }}
    QSlider::handle:horizontal:disabled {{
        background: {t['border']};
    }}
    QLabel:disabled {{
        color: {t['text_dim']};
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px 2px 2px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {t['scroll_handle']};
        border-radius: 4px;
        min-height: 32px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t['scroll_handle_hover']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
        background: transparent;
        border: none;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 0 2px 2px 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {t['scroll_handle']};
        border-radius: 4px;
        min-width: 32px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {t['scroll_handle_hover']};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0;
        background: transparent;
        border: none;
    }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: transparent;
    }}
    QWidget#FooterBox {{
        background: transparent;
        border: none;
    }}
    QLabel#FooterAuthor {{
        color: {t['text_dim']};
        font-size: 11px;
        background: transparent;
        padding: 0;
    }}
    QLabel#FooterDivider {{
        color: {t['border']};
        font-size: 11px;
        background: transparent;
        padding: 0 2px;
    }}
    QPushButton#FooterLink {{
        background: rgba(76, 141, 255, 0.12);
        border: 1px solid rgba(76, 141, 255, 0.35);
        border-radius: 8px;
        color: {t['accent']};
        font-size: 11px;
        padding: 0px 9px;
        min-height: 17px;
        max-height: 17px;
    }}
    QPushButton#FooterLink:hover {{
        background: rgba(76, 141, 255, 0.24);
    }}
    QStatusBar {{
        background: {t['panel']};
        border-top: 1px solid {t['border']};
        color: {t['text_dim']};
        padding: 3px 12px;
    }}
    QStatusBar::item {{
        border: none;
    }}
    QPushButton#Danger {{
        color: {t['danger']};
        border-color: {t['danger']};
    }}
    QPushButton#Danger:disabled {{
        color: {t['text_dim']};
        border-color: {t['border']};
    }}
    QPushButton:disabled {{
        color: {t['text_dim']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 26px;
    }}
    QComboBox::down-arrow {{
        image: none;
        width: 0;
        height: 0;
    }}
    QComboBox {{
        background: {t['panel_alt']};
        border: 1px solid {t['border']};
        border-radius: 8px;
        padding: 6px 10px;
    }}
    QComboBox QAbstractItemView {{
        background: {t['panel']};
        selection-background-color: {t['accent']};
    }}
    QCheckBox {{
        color: {t['text']};
        spacing: 8px;
    }}
    QSplitter::handle {{
        background: transparent;
    }}
    """
