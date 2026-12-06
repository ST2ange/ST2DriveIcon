# -*- coding: utf-8 -*-
"""DriveIcon Studio 兼容入口/门面。

作者：ST2ange | 基米奈 大肥鱼
应用实现已拆分到 driveicon 包；本文件保留启动入口并向后兼容 re-export。
"""
import logging
import os
import sys
from driveicon.qt_compat import *
from driveicon.constants import *
from driveicon.constants import __author__, __copyright__, __license__, __version__
from driveicon.models import *
from driveicon.win32_api import *
from driveicon.imaging import *
from driveicon.session import *
from driveicon.policy import *
from driveicon.presets import *
from driveicon.projects import *
from driveicon.writer import *
from driveicon.ui.theme import *
from driveicon.ui.widgets import *
from driveicon.ui.color_picker import *
from driveicon.ui.cropper import *
from driveicon.ui.dialogs import *
from driveicon.ui.export_dialog import *
from driveicon.ui.main_window import *

def setup_logging() -> str:
    """日志写到 app_storage_dir()/DriveIconStudio.log，并安装未捕获异常钩子。"""
    from driveicon.constants import LOG_FILENAME, app_storage_dir

    folder = app_storage_dir()
    log_path = os.path.join(folder, LOG_FILENAME)
    try:
        os.makedirs(folder, exist_ok=True)
        logging.basicConfig(
            filename=log_path, level=logging.INFO, encoding="utf-8",
            format="%(asctime)s %(levelname)s %(message)s",
        )
    except Exception:
        log_path = ""

    def handle_exception(exc_type, exc, tb):
        logging.critical("uncaught exception", exc_info=(exc_type, exc, tb))
        try:
            from driveicon.ui.dialogs import message_critical
            message_critical(
                None, "程序出错",
                f"{exc_type.__name__}: {exc}\n\n日志：{log_path or '不可用'}",
            )
        except Exception:
            pass

    sys.excepthook = handle_exception
    return log_path


def install_chinese_translations(app: "QApplication") -> None:
    """加载 Qt 自带中文翻译，让取色器等系统对话框显示中文。"""
    translator = QTranslator(app)
    candidates = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidates.append(os.path.join(base, "qtbase_zh_CN.qm"))
    try:
        candidates.append(
            os.path.join(
                QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath),
                "qtbase_zh_CN.qm",
            )
        )
    except Exception:
        pass
    for path in candidates:
        if os.path.exists(path) and translator.load(path):
            app.installTranslator(translator)
            app._zh_translator = translator      # 防止被回收
            return


def main() -> int:
    setup_logging()
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings, True)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    install_chinese_translations(app)
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    windows = MainWindow()
    windows.show()
    try:
        return app.exec()
    finally:
        logging.shutdown()


if __name__ == "__main__":
    sys.exit(main())
