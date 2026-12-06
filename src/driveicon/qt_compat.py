# -*- coding: utf-8 -*-
"""Qt 兼容层：PySide6 优先，PyQt6 回退。"""
import os
import sys

try:  # 首选 PySide6
    import PySide6  # noqa: F401
    from PySide6.QtCore import (
        QEvent, QFileInfo, QObject, QPoint, QPointF, QRect, QRunnable,
        QLibraryInfo, QRectF, QSettings, QSize, Qt, QThread, QThreadPool,
        QTimer, QTranslator, QUrl,
        Signal as _Signal,
    )
    from PySide6.QtGui import (
        QBrush, QColor, QCursor, QDesktopServices, QFont, QFontMetrics,
        QGuiApplication, QIcon, QImage, QImageReader, QLinearGradient,
        QPainter, QPainterPath, QPalette, QPen, QPixmap,
    )
    from PySide6.QtWidgets import (
        QAbstractItemView, QApplication, QButtonGroup, QCheckBox,
        QComboBox, QDialog, QFileDialog, QFileIconProvider, QFrame, QGridLayout,
        QHBoxLayout, QInputDialog, QLabel,
        QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
        QLayout, QProgressBar, QPushButton, QScrollArea,
        QSizePolicy, QSlider, QStyle,
        QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout, QWidget,
    )
    Signal = _Signal
    QT_API = "PySide6"
except ImportError:  # 回退 PyQt6
    import PyQt6  # noqa: F401
    from PyQt6.QtCore import (
        QEvent, QFileInfo, QObject, QPoint, QPointF, QRect, QRunnable,
        QLibraryInfo, QRectF, QSettings, QSize, Qt, QThread, QThreadPool,
        QTimer, QTranslator, QUrl,
        pyqtSignal,
    )
    from PyQt6.QtGui import (
        QBrush, QColor, QCursor, QDesktopServices, QFont, QFontMetrics,
        QGuiApplication, QIcon, QImage, QImageReader, QLinearGradient,
        QPainter, QPainterPath, QPalette, QPen, QPixmap,
    )
    from PyQt6.QtWidgets import (
        QAbstractItemView, QApplication, QButtonGroup, QCheckBox,
        QComboBox, QDialog, QFileDialog, QFileIconProvider, QFrame, QGridLayout,
        QHBoxLayout, QInputDialog, QLabel,
        QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
        QLayout, QProgressBar, QPushButton, QScrollArea,
        QSizePolicy, QSlider, QStyle,
        QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout, QWidget,
    )
    Signal = pyqtSignal
    QT_API = "PyQt6"
