# -*- coding: utf-8 -*-
"""主窗口：UI 编排、每盘状态、应用/导出/恢复。"""
import html
import logging
import os
import sys
import time
import threading
from ctypes import wintypes
from typing import List, Optional
from PIL import Image
from ..qt_compat import *
from ..constants import *
from ..models import *
from ..win32_api import *
from ..win32_api import _read_autorun_text
from .. import win32_api as win32
from ..imaging import *
from ..session import DriveDraft, DraftStateMap, SessionStore
from ..policy import RiskLevel, assess_drive_policy
from ..writer import IconWriter
from ..presets import DEFAULT_PRESET_NAME, PresetStore, StylePreset
from ..projects import DriveProjectStore
from .dialogs import (
    input_text, message_info, message_question, message_warning,
)
from .theme import *
from .widgets import *
from .color_picker import *
from .cropper import *
from .export_dialog import *


class PreviewSignals(QObject):
    ready = Signal(int, QImage)


class PreviewTask(QRunnable):
    """纯 PIL/QImage 预览任务；绝不创建 QPixmap 或访问控件。"""

    def __init__(self, gen_id: int, source_pil, norm_crop, style):
        super().__init__()
        self.gen_id = gen_id
        self.source_pil = source_pil
        self.norm_crop = norm_crop
        self.style = style
        self.signals = PreviewSignals()
        self.setAutoDelete(True)

    def run(self):
        try:
            frame = render_icon_pil(self.source_pil, self.norm_crop, self.style, 512)
            if frame is None:
                return
            frame = resize_rgba(frame, 176)
            self.signals.ready.emit(self.gen_id, pil_to_qimage(frame))
        except Exception:
            logging.exception("async preview failed")


PRESET_TWEAKED = "（当前已微调）"


class IOWorker(QThread):
    """后台 I/O Worker：仅做业务/PIL/文件操作，不触碰任何控件。"""

    progress = Signal(str)
    result = Signal(object)

    def __init__(self, mode, jobs, writer, cancel_event,
                 registry_writer=None, delete_registry=None,
                 refresh_shell=None, run_ie4uinit=None,
                 project_store=None, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.jobs = jobs
        self.writer = writer
        self.cancel_event = cancel_event
        self.cancel_requested = cancel_event
        self.registry_writer = registry_writer
        self.delete_registry = delete_registry
        self.refresh_shell = refresh_shell
        self.run_ie4uinit = run_ie4uinit
        self.project_store = project_store

    def run(self):
        try:
            if self.mode == "apply":
                self._run_apply()
            elif self.mode == "restore":
                self._run_restore()
            elif self.mode == "export":
                self._run_export()
        except Exception as exc:
            logging.exception("I/O worker failed")
            self.result.emit({"mode": self.mode, "fatal": str(exc)})

    def _run_apply(self):
        ok, failed = [], []
        total = len(self.jobs)
        for index, job in enumerate(self.jobs, 1):
            if self.cancel_event.is_set():
                failed.append("已取消剩余磁盘")
                break
            entry = job["entry"]
            self.progress.emit(f"正在写入 {entry.letter}: ({index}/{total})…")
            try:
                base = render_cropped_pil(job["source_pil"], job["crop"], None)
                if base is None:
                    raise ValueError("裁剪区域无效")
                info = self.writer.write_drive(
                    entry, base, job["style"],
                    write_registry=job["write_registry"],
                    registry_writer=self.registry_writer,
                    refresh_shell=None, refresh=False,
                )
                if self.project_store is not None:
                    try:
                        self.project_store.save_project(
                            entry,
                            job["source_pil"],
                            job["crop"],
                            job["zoom"],
                            job["pan"],
                            job["style"],
                            job["stroke_enabled"],
                            job["shadow_enabled"],
                            job["write_registry"],
                        )
                    except Exception:
                        logging.exception("project snapshot save failed")
                ok.append((entry, info))
            except Exception as exc:
                failed.append(f"{entry.letter}: {exc}")

        for entry, _info in ok:
            if self.refresh_shell is not None:
                self.refresh_shell(entry.letter, rebuild_cache=False)
        if ok and self.run_ie4uinit is not None:
            self.run_ie4uinit()
        self.result.emit({"mode": "apply", "ok": ok, "failed": failed,
                          "canceled": self.cancel_event.is_set()})

    def _run_restore(self):
        ok, failed = [], []
        total = len(self.jobs)
        for index, entry in enumerate(self.jobs, 1):
            if self.cancel_event.is_set():
                failed.append("已取消剩余磁盘")
                break
            self.progress.emit(f"正在恢复 {entry.letter}: ({index}/{total})…")
            try:
                info = self.writer.restore_drive(
                    entry, delete_registry=self.delete_registry,
                    refresh_shell=None, refresh=False,
                )
                ok.append((entry, info))
            except Exception as exc:
                failed.append(f"{entry.letter}: {exc}")
        for entry, _info in ok:
            if self.refresh_shell is not None:
                self.refresh_shell(entry.letter, rebuild_cache=False)
        if ok and self.run_ie4uinit is not None:
            self.run_ie4uinit()
        self.result.emit({"mode": "restore", "ok": ok, "failed": failed,
                          "canceled": self.cancel_event.is_set()})

    def _run_export(self):
        job = self.jobs[0]
        self.progress.emit("正在导出图标文件…")
        info = self.writer.export_folder(**job)
        self.result.emit({"mode": "export", "ok": [info], "failed": [],
                          "canceled": self.cancel_event.is_set()})


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._session = SessionStore()
        self._draft_map = DraftStateMap(self._session)
        self._writer = IconWriter()
        self._preset_store = PresetStore()
        self._projects = DriveProjectStore()
        self._last_export_dir = ""
        self.dark = detect_dark_mode()
        self.theme = THEME_DARK if self.dark else THEME_LIGHT
        self.theme_mode = "auto"                     # auto / dark / light
        self._stroke_color = QColor(255, 255, 255)
        self._separators: list = []
        self._shadow_sliders: list = []
        self._shadow_widgets: list = []
        self._stroke_widgets: list = []
        self._preset_syncing = False
        self._preset_locked_name = ""

        self.setWindowTitle(f"{APP_NAME}  v{APP_VERSION}")
        icon = app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1280, 800)
        self.setMinimumSize(1200, 720)
        self.setAcceptDrops(True)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(30)
        self._preview_timer.timeout.connect(self._start_async_preview)
        self._preview_gen = 0
        self._preview_pool = QThreadPool(self)
        self._preview_pool.setMaxThreadCount(2)
        self._io_thread = None
        self._io_busy = False
        self._finishing_io = False
        self._pending_hotplug_refresh = False
        self._io_cancel = threading.Event()
        self._closing = False
        self._uipi_drop_enabled = False
        self._hotplug_timer = QTimer(self)
        self._hotplug_timer.setSingleShot(True)
        self._hotplug_timer.setInterval(350)
        self._hotplug_timer.timeout.connect(self._on_hotplug_refresh)

        self._settings = QSettings(
            os.path.join(app_storage_dir(), SETTINGS_FILENAME),
            QSettings.Format.IniFormat,
        )
        self._confirm_unsaved_on_close = (
            os.environ.get("QT_QPA_PLATFORM") != "offscreen"
        )

        self._build_ui()
        self.setStyleSheet(build_stylesheet(self.theme))
        self._load_settings()
        self._connect_system_theme()
        self._refresh_drives()

    # ---------- SessionStore 兼容代理（测试与旧调用仍可读写） ----------

    @property
    def _drives(self) -> List[DriveEntry]:
        return self._session.drives

    @_drives.setter
    def _drives(self, values: List[DriveEntry]) -> None:
        self._session.set_drives(list(values))

    @property
    def _current(self) -> Optional[DriveEntry]:
        return self._session.current_drive()

    @_current.setter
    def _current(self, entry: Optional[DriveEntry]) -> None:
        self._session.set_active_drive(entry)

    @property
    def _crop_states(self) -> DraftStateMap:
        return self._draft_map

    def _load_settings(self) -> None:
        mode = str(self._settings.value("theme_mode", "auto"))
        if mode not in ("auto", "dark", "light"):
            mode = "auto"
        self.theme_mode = mode
        index = {"auto": 0, "dark": 1, "light": 2}[mode]
        self.cmb_theme.blockSignals(True)
        self.cmb_theme.setCurrentIndex(index)
        self.cmb_theme.blockSignals(False)
        self._apply_theme()
        geometry = self._settings.value("geometry")
        if geometry is not None:
            try:
                self.restoreGeometry(geometry)
            except Exception:
                pass
        self._last_export_dir = str(self._settings.value("export_dir", "") or "")

    def _connect_system_theme(self) -> None:
        try:
            hints = QGuiApplication.styleHints()
            if hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(self._on_system_scheme_changed)
        except Exception:
            pass

    def _on_system_scheme_changed(self, *_args) -> None:
        if self.theme_mode == "auto":
            self._apply_theme()

    def showEvent(self, event):
        super().showEvent(event)
        if (not self._uipi_drop_enabled and sys.platform == "win32"
                and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
                and win32.is_admin()):
            try:
                hwnd = int(self.winId())
                if win32.enable_uipi_file_drop(hwnd):
                    self._uipi_drop_enabled = True
            except Exception:
                logging.exception("enable_uipi_file_drop failed")
        self._apply_titlebar_theme()

    def _handle_wm_dropfiles(self, hdrop: int) -> None:
        """管理员模式 WM_DROPFILES 路由：磁盘行挂图，其他区域导入当前盘。"""
        try:
            if self._io_busy:
                self.statusBar().showMessage("后台任务执行中，已忽略拖入的文件")
                return
            path = win32.drag_query_file(hdrop, 0)
            if not path:
                return
            if os.path.splitext(path)[1].lower() not in SUPPORTED_IMAGE_EXT:
                return
            x, y = win32.drag_query_point(hdrop)
            viewport = self.drive_list.viewport()
            local = viewport.mapFrom(self, QPointF(x, y).toPoint())
            row = self.drive_list.indexAt(local).row()
            if 0 <= row < len(self._drives):
                self._on_image_dropped(row, path)
            else:
                self._load_image(path)
        finally:
            win32.drag_finish(hdrop)

    def _save_window_settings(self) -> None:
        try:
            self._settings.setValue("theme_mode", self.theme_mode)
            self._settings.setValue("geometry", self.saveGeometry())
            self._settings.sync()
        except Exception:
            pass

    def closeEvent(self, event):
        if self._confirm_unsaved_on_close and not self._closing:
            try:
                unsaved = self._collect_unsaved_changes()
            except Exception:
                unsaved = []
            if unsaved and not self._confirm_close_with_unsaved(unsaved):
                event.ignore()
                return
        self._closing = True
        self._preview_timer.stop()
        self._hotplug_timer.stop()
        self._preview_gen += 1
        try:
            active_io = self._io_busy or self._io_thread is not None
            active_preview = self._preview_pool.activeThreadCount() > 0
            if active_io:
                self._io_cancel.set()
            if active_io or active_preview:
                if not self.wait_for_tasks(15000):
                    self._closing = False
                    self._save_window_settings()
                    self.statusBar().showMessage("后台任务尚未结束，已取消关闭")
                    event.ignore()
                    return
        except Exception:
            logging.exception("closeEvent task drain failed")
        self._preview_timer.stop()
        self._hotplug_timer.stop()
        self._preview_gen += 1
        self._closing = False
        self._save_window_settings()
        super().closeEvent(event)

    # ---------- UI 构建

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(20, 18, 20, 14)
        outer.setSpacing(16)

        # 顶部标题栏（与三栏一致的卡片容器）
        header_card = QFrame()
        header_card.setObjectName("Card")
        self.header_card = header_card
        header = QHBoxLayout(header_card)
        header.setContentsMargins(16, 12, 16, 12)
        header.setSpacing(10)
        title_box = QVBoxLayout()
        title_box.setSpacing(3)

        title_row = QHBoxLayout()
        title_row.setSpacing(9)
        lbl_title = QLabel(APP_NAME)
        lbl_title.setObjectName("Title")
        title_row.addWidget(lbl_title)
        self.lbl_title_version = QLabel(f"v{APP_VERSION}")
        self.lbl_title_version.setObjectName("Title")
        title_row.addWidget(self.lbl_title_version)
        title_row.addStretch(1)
        title_box.addLayout(title_row)

        lbl_sub = QLabel("选择磁盘 · 导入图片 · 拖拽裁剪 · 一键应用")
        lbl_sub.setObjectName("Subtitle")
        title_box.addWidget(lbl_sub)

        header.addLayout(title_box)
        header.addStretch(1)

        self.lbl_admin = QLabel()
        header.addWidget(self.lbl_admin)

        self.cmb_theme = FlatComboBox()
        self.cmb_theme.addItems(["跟随系统", "深色", "浅色"])
        self.cmb_theme.setFixedWidth(98)
        self.cmb_theme.setToolTip("界面配色")
        self.cmb_theme.currentIndexChanged.connect(self._on_theme_changed)
        header.addWidget(self.cmb_theme)

        self.btn_refresh = QPushButton("刷新盘符")
        self.btn_refresh.clicked.connect(self._refresh_drives)
        header.addWidget(self.btn_refresh)
        outer.addWidget(header_card)

        # 主体三栏
        body = QHBoxLayout()
        body.setSpacing(16)
        outer.addLayout(body, 1)

        # 左：盘符列表
        left_card = QFrame()
        left_card.setObjectName("Card")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(16, 16, 16, 20)
        left_layout.setSpacing(12)
        lbl_left = QLabel("目标磁盘　·　Ctrl/Shift 多选")
        lbl_left.setObjectName("SectionTitle")
        left_layout.addWidget(lbl_left)

        self.drive_list = DriveListWidget()
        self.drive_list.setSpacing(2)
        self.drive_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.drive_list.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.drive_list.verticalScrollBar().setSingleStep(14)
        self.drive_list.setToolTip("Ctrl / Shift 可多选多个磁盘，点「确定并应用图标」会一次写入全部选中磁盘；也可以把图片拖到某一行")
        self._drive_delegate = DriveRowDelegate(self.drive_list)
        self.drive_list.setItemDelegate(self._drive_delegate)
        self.drive_list.currentRowChanged.connect(self._on_drive_selected)
        self.drive_list.itemSelectionChanged.connect(self._on_selection_changed)
        self.drive_list.imageDropped.connect(self._on_image_dropped)
        self.drive_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        left_layout.addWidget(self.drive_list, 1)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background: {self.theme['border']}; border: none;")
        self._separators.append(sep)
        left_layout.addWidget(sep)

        self.lbl_drive_info = QLabel("未选择磁盘")
        self.lbl_drive_info.setObjectName("Subtitle")
        self.lbl_drive_info.setWordWrap(True)
        self.lbl_drive_info.setMinimumHeight(148)
        self.lbl_drive_info.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        left_layout.addWidget(self.lbl_drive_info)

        self.lbl_usage = QLabel("空间占用：—")
        self.lbl_usage.setObjectName("Subtitle")
        left_layout.addWidget(self.lbl_usage)

        self.usage_bar = QProgressBar()
        self.usage_bar.setFixedHeight(6)
        self.usage_bar.setTextVisible(False)
        self.usage_bar.setRange(0, 1000)
        self.usage_bar.setValue(0)
        left_layout.addWidget(self.usage_bar)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setFixedHeight(1)
        sep2.setStyleSheet(f"background: {self.theme['border']}; border: none;")
        self._separators.append(sep2)
        left_layout.addWidget(sep2)

        lbl_rename = QLabel("磁盘名称")
        lbl_rename.setObjectName("SectionTitle")
        left_layout.addWidget(lbl_rename)

        rename_row = QHBoxLayout()
        rename_row.setSpacing(6)
        self.edit_label = QLineEdit()
        self.edit_label.setPlaceholderText("输入新名称")
        self.edit_label.setMaxLength(32)
        self.edit_label.returnPressed.connect(self._rename_drive)
        rename_row.addWidget(self.edit_label, 1)
        self.btn_rename = QPushButton("改名")
        self.btn_rename.setFixedWidth(58)
        self.btn_rename.clicked.connect(self._rename_drive)
        self.btn_rename.setEnabled(False)
        rename_row.addWidget(self.btn_rename)
        left_layout.addLayout(rename_row)

        self.lbl_rename_hint = QLabel("名称写在磁盘内部，换电脑依然显示")
        self.lbl_rename_hint.setObjectName("Subtitle")
        self.lbl_rename_hint.setWordWrap(True)
        left_layout.addWidget(self.lbl_rename_hint)

        left_card.setFixedWidth(330)
        body.addWidget(left_card)

        # 中：裁剪区
        center_card = QFrame()
        center_card.setObjectName("Card")
        center_layout = QVBoxLayout(center_card)
        center_layout.setContentsMargins(10, 12, 10, 12)
        center_layout.setSpacing(10)

        center_head = QHBoxLayout()
        lbl_mid = QLabel("裁剪区域 · 1:1")
        lbl_mid.setObjectName("SectionTitle")
        center_head.addWidget(lbl_mid)
        center_head.addStretch(1)
        self.btn_pick = QPushButton("选择图片")
        self.btn_pick.clicked.connect(self._pick_image)
        center_head.addWidget(self.btn_pick)
        self.btn_reset_crop = QPushButton("重置裁剪")
        self.btn_reset_crop.clicked.connect(self._reset_crop_clicked)
        self.btn_reset_crop.setEnabled(False)
        center_head.addWidget(self.btn_reset_crop)

        self.btn_resume_edit = QPushButton("继续修改")
        self.btn_resume_edit.setObjectName("ResumeBtn")
        self.btn_resume_edit.setToolTip(
            "恢复该磁盘上次应用时的原图、裁剪位置与全部风格参数，继续微调"
        )
        self.btn_resume_edit.clicked.connect(self._resume_drive_project)
        self.btn_resume_edit.setVisible(False)
        center_head.addWidget(self.btn_resume_edit)

        self.btn_cancel = QPushButton("取消编辑")
        self.btn_cancel.clicked.connect(self._cancel_edit)
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setToolTip("放弃当前裁剪，回到该磁盘的图标预览（Esc）")
        center_head.addWidget(self.btn_cancel)

        center_head.addSpacing(6)
        self.chk_lock = QCheckBox("锁定 1:1")
        self.chk_lock.setChecked(True)
        self.chk_lock.setToolTip("勾选：拖角时保持正方形；取消：可裁成任意长方形")
        self.chk_lock.toggled.connect(self._on_lock_toggled)
        center_head.addWidget(self.chk_lock)
        center_layout.addLayout(center_head)

        # 裁剪形状分段按钮 + 圆角弧度滑块
        shape_bar = QHBoxLayout()
        shape_bar.setSpacing(6)
        shape_bar.setContentsMargins(0, 2, 0, 2)
        lbl_shape = QLabel("裁剪形状")
        lbl_shape.setObjectName("SectionTitle")
        shape_bar.addWidget(lbl_shape)

        self.shape_group = QButtonGroup(self)
        self.shape_group.setExclusive(True)
        self._shape_buttons = {}
        for key in (SHAPE_SQUARE, SHAPE_ROUNDED, SHAPE_CIRCLE):
            btn = QPushButton(SHAPE_LABELS[key])
            btn.setCheckable(True)
            btn.setObjectName("Segment")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(64)
            btn.clicked.connect(lambda _checked=False, k=key: self._on_shape_changed(k))
            self.shape_group.addButton(btn)
            self._shape_buttons[key] = btn
            shape_bar.addWidget(btn)
        self._shape_buttons[SHAPE_SQUARE].setChecked(True)

        shape_bar.addSpacing(12)
        self.lbl_radius = QLabel(f"圆角 {DEFAULT_RADIUS_PERCENT}%")
        self.lbl_radius.setObjectName("Subtitle")
        self.lbl_radius.setMinimumWidth(64)
        shape_bar.addWidget(self.lbl_radius)

        self.slider_radius = QSlider(Qt.Orientation.Horizontal)
        self.slider_radius.setRange(0, 50)
        self.slider_radius.setValue(DEFAULT_RADIUS_PERCENT)
        self.slider_radius.setMinimumWidth(110)
        self.slider_radius.setMaximumWidth(190)
        self.slider_radius.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.slider_radius.valueChanged.connect(self._on_radius_changed)
        shape_bar.addWidget(self.slider_radius)
        shape_bar.addStretch(1)

        self._radius_widgets = (self.lbl_radius, self.slider_radius)
        center_layout.addLayout(shape_bar)

        self.cropper = ImageCropper()
        self._sync_shape_label()
        self.cropper.cropChanged.connect(self._schedule_previews)
        self.cropper.cancelRequested.connect(self._cancel_edit)
        self.cropper.applyRequested.connect(self._apply_icon)
        self.cropper.shapeRequested.connect(self._on_shape_changed)

        center_layout.addWidget(self.cropper, 1)

        self.lbl_hint = QLabel(
            "裁剪：拖角缩放 · Alt 居中 · Ctrl 对边 · Shift 正方形\n"
            "视图：Alt+滚轮 按鼠标位置缩放 · 右键拖动 平移画布\n"
            "快捷：Ctrl+V 贴图 · 1/2/3 形状 · Enter 应用 · Esc 取消"
        )
        self.lbl_hint.setObjectName("HintBar")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center_layout.addWidget(self.lbl_hint)

        body.addWidget(center_card, 1)

        # 右：预览与应用
        right_card = QFrame()
        right_card.setObjectName("Card")
        self.right_card = right_card
        right_card_outer = QVBoxLayout(right_card)
        right_card_outer.setContentsMargins(0, 0, 0, 0)
        right_card_outer.setSpacing(0)

        right_scroll = QScrollArea()
        right_scroll.setObjectName("RightScroll")
        self.right_scroll = right_scroll
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.viewport().setObjectName("RightViewport")

        right_inner = QWidget()
        right_inner.setObjectName("RightInner")
        right_layout = QVBoxLayout(right_inner)
        right_layout.setContentsMargins(14, 14, 18, 14)
        right_layout.setSpacing(10)
        right_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        right_scroll.setWidget(right_inner)
        right_card_outer.addWidget(right_scroll, 1)

        # 操作按钮固定在滚动区外，窗口较矮时也不会被滚出视口
        action_box = QWidget()
        action_box.setObjectName("ActionBox")
        action_layout = QVBoxLayout(action_box)
        action_layout.setContentsMargins(14, 0, 18, 14)
        action_layout.setSpacing(10)
        right_card_outer.addWidget(action_box)

        preset_head = QHBoxLayout()
        preset_head.setSpacing(6)
        lbl_preset = QLabel("预设")
        lbl_preset.setObjectName("SectionTitle")
        preset_head.addWidget(lbl_preset)
        preset_head.addStretch(1)
        self.btn_preset_save = QPushButton("保存")
        self.btn_preset_save.setObjectName("CompactBtn")
        self.btn_preset_save.setMinimumWidth(44)
        self.btn_preset_save.clicked.connect(self._save_preset)
        preset_head.addWidget(self.btn_preset_save)
        self.btn_preset_delete = QPushButton("删除")
        self.btn_preset_delete.setObjectName("CompactBtn")
        self.btn_preset_delete.setMinimumWidth(44)
        self.btn_preset_delete.clicked.connect(self._delete_preset)
        preset_head.addWidget(self.btn_preset_delete)
        right_layout.addLayout(preset_head)

        self.cmb_preset = FlatComboBox()
        self.cmb_preset.setMinimumWidth(108)
        self.cmb_preset.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cmb_preset.currentIndexChanged.connect(self._on_preset_selected)
        right_layout.addWidget(self.cmb_preset)

        lbl_right = QLabel("效果预览")
        lbl_right.setObjectName("SectionTitle")
        right_layout.addWidget(lbl_right)

        self.preview_256 = PreviewBox(176, "256×256 · 大图标")
        right_layout.addWidget(self.preview_256, 0, Qt.AlignmentFlag.AlignHCenter)

        self.lbl_shape_state = QLabel("当前形状：方形")
        self.lbl_shape_state.setObjectName("Subtitle")
        right_layout.addWidget(self.lbl_shape_state)

        stroke_head = QHBoxLayout()
        stroke_head.setSpacing(8)
        self.chk_stroke = QCheckBox("描边")
        self.chk_stroke.setToolTip("在图标外轮廓内侧加一圈等宽描边")
        self.chk_stroke.toggled.connect(self._on_stroke_toggled)
        stroke_head.addWidget(self.chk_stroke)
        stroke_head.addStretch(1)
        self.btn_stroke_color = QPushButton()
        self.btn_stroke_color.setFixedSize(36, 22)
        self.btn_stroke_color.setToolTip("选择描边颜色")
        self.btn_stroke_color.setEnabled(False)
        self.btn_stroke_color.clicked.connect(self._pick_stroke_color)
        stroke_head.addWidget(self.btn_stroke_color)
        right_layout.addLayout(stroke_head)

        stroke_row = QHBoxLayout()
        stroke_row.setSpacing(6)
        self.slider_stroke = QSlider(Qt.Orientation.Horizontal)
        self.slider_stroke.setRange(1, 24)
        self.slider_stroke.setValue(DEFAULT_STROKE)
        self.slider_stroke.setEnabled(False)
        self.slider_stroke.valueChanged.connect(self._on_stroke_width_changed)
        stroke_row.addWidget(self.slider_stroke, 1)
        self.lbl_stroke = QLabel(f"{DEFAULT_STROKE} px")
        self.lbl_stroke.setObjectName("Subtitle")
        self.lbl_stroke.setFixedWidth(40)
        stroke_row.addWidget(self.lbl_stroke)
        right_layout.addLayout(stroke_row)
        self._stroke_widgets = [self.btn_stroke_color, self.slider_stroke, self.lbl_stroke]

        self.chk_shadow = QCheckBox("阴影")
        self.chk_shadow.setToolTip("在图标下方投影：可调方位、距离、透明度、模糊")
        self.chk_shadow.toggled.connect(self._on_shadow_toggled)
        right_layout.addWidget(self.chk_shadow)

        shadow_grid = QGridLayout()
        shadow_grid.setContentsMargins(0, 0, 0, 0)
        shadow_grid.setHorizontalSpacing(6)
        shadow_grid.setVerticalSpacing(2)
        self.slid_shadow_angle = self._add_shadow_row(shadow_grid, 0, "方位", 0, 359, 45, "°")
        self.slid_shadow_dist = self._add_shadow_row(shadow_grid, 1, "距离", 0, 40, 8, "px")
        self.slid_shadow_opacity = self._add_shadow_row(shadow_grid, 2, "透明", 0, 100, 55, "%")
        self.slid_shadow_blur = self._add_shadow_row(shadow_grid, 3, "模糊", 0, 24, 6, "")
        right_layout.addLayout(shadow_grid)

        self.chk_registry = QCheckBox("同时写入注册表（仅本地磁盘）")
        self.chk_registry.setChecked(True)
        self.chk_registry.toggled.connect(self._on_preset_controls_changed)
        right_layout.addWidget(self.chk_registry)

        right_layout.addStretch(1)

        self.btn_apply = QPushButton("确定并应用图标")
        self.btn_apply.setObjectName("Primary")
        self.btn_apply.clicked.connect(self._apply_icon)
        self.btn_apply.setEnabled(False)
        action_layout.addWidget(self.btn_apply)

        self.btn_export = QPushButton("导出图片文件")
        self.btn_export.setEnabled(True)
        self.btn_export.setToolTip("导出 icon.ico 和 16~256 的 PNG 套装到一个文件夹")
        self.btn_export.clicked.connect(self._export_ico)
        action_layout.addWidget(self.btn_export)

        self.btn_restore = QPushButton("恢复默认图标")
        self.btn_restore.setObjectName("Danger")
        self.btn_restore.clicked.connect(self._restore_icon)
        action_layout.addWidget(self.btn_restore)

        self.btn_elevate = QPushButton("以管理员身份重启")
        self.btn_elevate.clicked.connect(self._elevate)
        self.btn_elevate.setVisible(not win32.is_admin())
        action_layout.addWidget(self.btn_elevate)

        right_card.setFixedWidth(316)
        body.addWidget(right_card)

        self.statusBar().showMessage(f"就绪　·　{APP_NAME} v{APP_VERSION}　·　{APP_AUTHOR}")
        self._build_status_footer()
        self._update_admin_badge()
        self._update_radius_enabled()
        self._sync_shape_label()
        self._update_stroke_button()
        self._apply_theme()
        self._reload_presets()

    # ---------- 盘符

    def _refresh_drives(self, save_current: bool = True,
                         only_if_changed: bool = False) -> None:
        if self._io_busy and not self._finishing_io:
            self._pending_hotplug_refresh = True
            return
        old_current = self._current
        keep_identity = old_current.identity if old_current else None
        # clear() 会触发 currentRowChanged(-1)，旧实现会在这里把刚清理的草稿又写回去。
        # 用 blockSignals 隔离清空/重建过程，再显式调用一次 _on_drive_selected。
        if save_current and old_current is not None:
            self._save_crop_state()

        old_signature = self._drives_signature()
        selected_identities = self._selected_identities()

        try:
            scanned = win32.scan_drives()
        except Exception:
            scanned = []

        if only_if_changed and self._signature_of(scanned) == old_signature:
            return

        self.drive_list.blockSignals(True)
        try:
            self.drive_list.clear()
            self._drives = scanned

            valid_identities = {d.identity for d in self._drives}
            # SessionStore.set_drives 已清理无效草稿；这里保留 valid 集合用于选中恢复。

            if not self._drives:
                item = QListWidgetItem("未检测到可用磁盘")
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                self.drive_list.addItem(item)
                self._current = None
                self._reset_drive_ui()
                self.lbl_drive_info.setText("请插入 U 盘后点击「刷新盘符」")
                self.statusBar().showMessage("未检测到可用磁盘")
                return

            for d in self._drives:
                mark = " ★" if d.is_removable else ""
                has_icon = " · 自定义" if drive_has_custom_icon(d.letter, d.root) else ""
                policy = assess_drive_policy(d)
                risk = f" · {policy.badge}" if policy.badge else ""
                text = f"{d.letter}:  {d.label or '无卷标'}{mark}\n{d.type_text} · {human_size(d.total)}{has_icon}{risk}"
                item = QListWidgetItem(text)
                item.setSizeHint(QSize(0, DriveRowDelegate.ROW_HEIGHT))
                item.setData(
                    Qt.ItemDataRole.UserRole, self._drive_row_meta(d, policy)
                )
                self.drive_list.addItem(item)

            target_row = 0
            if keep_identity:
                for idx, d in enumerate(self._drives):
                    if d.identity == keep_identity:
                        target_row = idx
                        break

            if keep_identity not in valid_identities:
                self._current = None
            self.drive_list.setCurrentRow(target_row)
            for idx, d in enumerate(self._drives):
                if d.identity in selected_identities:
                    item = self.drive_list.item(idx)
                    if item is not None:
                        item.setSelected(True)
        finally:
            self.drive_list.blockSignals(False)

        if self._drives:
            self._on_drive_selected(self.drive_list.currentRow())
            self.statusBar().showMessage(f"检测到 {len(self._drives)} 个磁盘")

    def _drive_row_meta(self, d: "DriveEntry", policy) -> dict:
        """列表行绘制所需的全部数据；缩略图在此一次性取好，paint 中不做 IO。"""
        thumb = load_drive_icon(d)
        if thumb.isNull():
            thumb = QPixmap()
        else:
            thumb = thumb.scaled(
                32, 32,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        has_custom = drive_has_custom_icon(d.letter, d.root)
        has_project = self._projects.has_project(d)
        used = d.total - d.free
        percent = (used / d.total * 100.0) if d.total else 0.0

        chips = [("usb" if d.is_removable else "local",
                  "U盘" if d.is_removable else "本地")]
        if has_custom:
            chips.append(("custom", "已自定义"))
        if policy.level == RiskLevel.SYSTEM:
            chips.append(("system", "系统盘"))
        elif policy.level == RiskLevel.BOOT_PE:
            chips.append(("pe", "PE/引导"))
        if policy.level == RiskLevel.READONLY:
            chips.append(("readonly", "只读"))
        if has_project:
            chips.append(("project", "有工程"))

        subtitle = f"{d.fs or '未知'} · {human_size(d.total)}"
        return {
            "thumb": thumb,
            "letter": d.letter,
            "label": d.label or "无卷标",
            "title": f"{d.letter}:  {d.label or '无卷标'}",
            "subtitle": subtitle,
            "removable": d.is_removable,
            "custom": has_custom,
            "risk": policy.level,
            "usage_percent": percent,
            "has_project": has_project,
            "chips": chips,
        }

    def _drives_signature(self) -> tuple:
        return self._signature_of(self._drives)

    @staticmethod
    def _signature_of(drives: List[DriveEntry]) -> tuple:
        return tuple(
            (d.identity, d.label, d.free, d.total, d.drive_type,
             drive_has_custom_icon(d.letter, d.root))
            for d in drives
        )

    def selected_drives(self) -> List["DriveEntry"]:
        """当前多选的全部磁盘（保持列表顺序）。"""
        rows = sorted(
            self.drive_list.row(item) for item in self.drive_list.selectedItems()
        )
        return [self._drives[row] for row in rows if 0 <= row < len(self._drives)]

    def _selected_identities(self) -> set:
        identities = set()
        for item in self.drive_list.selectedItems():
            row = self.drive_list.row(item)
            if 0 <= row < len(self._drives):
                identities.add(self._drives[row].identity)
        return identities

    def _reset_drive_ui(self) -> None:
        """清空所有与当前磁盘相关的 UI，避免拔盘/空列表后残留。"""
        self.lbl_drive_info.setText("未选择磁盘")
        self.lbl_usage.setText("空间占用：—")
        self.cropper.show_preview(None, "", "")
        self.preview_256.clear()
        self.usage_bar.setValue(0)
        self.usage_bar.setToolTip("")
        if hasattr(self, "btn_resume_edit"):
            self.btn_resume_edit.setVisible(False)
        self.edit_label.clear()
        self.edit_label.setPlaceholderText("输入新名称")
        self.edit_label.setEnabled(False)
        self.btn_rename.setEnabled(False)
        self.btn_apply.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.btn_reset_crop.setEnabled(False)
        self.btn_export.setEnabled(True)
        self._update_radius_enabled()
        self._update_apply_enabled()

    def _sync_session_selection(self) -> None:
        identities = []
        for item in self.drive_list.selectedItems():
            row = self.drive_list.row(item)
            if 0 <= row < len(self._drives):
                identities.append(self._drives[row].identity)
        active = self._current
        if active is not None and any(d.identity == active.identity for d in self._drives):
            self._session.set_selection(active.identity, identities)
        else:
            # 兼容测试/临时 current 不在扫描列表中的场景：保留 active_drive，只同步选中集合。
            valid = {d.identity for d in self._drives}
            self._session.selected_identities = [
                identity for identity in identities if identity in valid
            ]

    def _on_selection_changed(self) -> None:
        self._sync_session_selection()
        self._update_apply_enabled()
        self._update_selection_summary()

    def _selection_drives(self) -> List[DriveEntry]:
        rows = []
        for item in self.drive_list.selectedItems():
            row = self.drive_list.row(item)
            if 0 <= row < len(self._drives):
                rows.append(self._drives[row])
        return rows

    @staticmethod
    def _usage_text(used: int, total: int, prefix: str = "空间占用") -> str:
        percent = (used / total * 100.0) if total else 0.0
        return (
            f"{prefix}：已用 {human_size(used)} / {human_size(total)}"
            f"（{percent:.1f}%）"
        )

    def _update_selection_summary(self) -> None:
        if not hasattr(self, "lbl_usage"):
            return
        selected = self._selection_drives()
        if len(selected) >= 2:
            total = sum(d.total for d in selected)
            free = sum(d.free for d in selected)
            used = max(0, total - free)
            percent = (used / total * 100.0) if total else 0.0
            self.usage_bar.setValue(int(percent * 10))
            self.usage_bar.setToolTip(
                f"多选共 {len(selected)} 个磁盘：已用 {human_size(used)} / 共 {human_size(total)}"
            )
            self.lbl_usage.setText(
                self._usage_text(used, total, f"空间占用（多选 {len(selected)} 盘）")
            )
            mounted = sum(
                1 for d in selected
                if self._session.get_draft(d.identity) is not None
            )
            risks = []
            for d in selected:
                badge = assess_drive_policy(d).badge
                if badge and badge not in risks:
                    risks.append(badge)
            letters = "、".join(f"{d.letter}:" for d in selected)
            risk_line = (
                f"<br><span style=\"color:{self.theme['danger']};\">"
                f"风险：{' / '.join(risks)}</span>"
                if risks else ""
            )
            self.lbl_drive_info.setTextFormat(Qt.TextFormat.RichText)
            self.lbl_drive_info.setText(
                f"已选中 <b>{len(selected)}</b> 个磁盘：{html.escape(letters)}<br>"
                f"总容量：{human_size(total)}　总可用：{human_size(free)}<br>"
                f"多选总占用：{percent:.1f}%　已挂图：{mounted} / {len(selected)}"
                f"{risk_line}"
            )
            if not self.edit_label.hasFocus():
                self.edit_label.clear()
            self.edit_label.setPlaceholderText("多选时不支持改名，请单选磁盘")
            self.edit_label.setEnabled(False)
            self.btn_rename.setEnabled(False)
            return

        if self._current is not None:
            st = custom_icon_status(self._current.letter, self._current.root)
            self._render_drive_info(self._current, st)
            used = self._current.total - self._current.free
            percent = (used / self._current.total * 100.0) if self._current.total else 0.0
            self.lbl_usage.setText(self._usage_text(used, self._current.total))
            if not self.edit_label.hasFocus():
                self.edit_label.setText(self._current.label)
            self.edit_label.setPlaceholderText("输入新名称")
            self.edit_label.setEnabled(not self._io_busy)
            self.btn_rename.setEnabled(not self._io_busy)
        else:
            self.lbl_usage.setText("空间占用：—")
            self.edit_label.setPlaceholderText("输入新名称")
            self.edit_label.setEnabled(False)
            self.btn_rename.setEnabled(False)

    def _update_apply_enabled(self) -> None:
        """当前图或任一选中盘有草稿时可应用；D 预览 + E 已挂图的多选场景不能被禁用。"""
        if not hasattr(self, "btn_apply"):
            return
        self._sync_session_selection()
        enabled = self.cropper.has_image() or self._session.has_applicable_draft(
            self._session.selected_identities
        )
        self.btn_apply.setEnabled(enabled)
        self._sync_resume_button()

    def _sync_resume_button(self) -> None:
        """单选且该盘有工程快照时显示「继续修改」；多选/无快照/忙碌时隐藏。"""
        if not hasattr(self, "btn_resume_edit"):
            return
        visible = (
            not self._io_busy
            and self._current is not None
            and len(self._selection_drives()) <= 1
            and self._projects.has_project(self._current)
        )
        self.btn_resume_edit.setVisible(visible)
        self.btn_resume_edit.setEnabled(visible)

    def _on_drive_selected(self, row: int) -> None:
        self._on_drive_selected_impl(row)
        self._update_selection_summary()

    def _on_drive_selected_impl(self, row: int) -> None:
        if row < 0 or row >= len(self._drives):
            self._save_crop_state()
            self._current = None
            self._reset_drive_ui()
            return

        d = self._drives[row]
        same = self._current is not None and self._current.identity == d.identity
        if not same:
            self._save_crop_state()

        self._current = d
        self.edit_label.setEnabled(True)
        self.edit_label.setText(d.label)
        self.btn_rename.setEnabled(True)

        st = custom_icon_status(d.letter, d.root)
        status = describe_icon_status_from(st)
        is_custom = bool(st["our_autorun"] or st["autorun_icon"] or st["registry"])
        color = self.theme["success"] if is_custom else self.theme["text_dim"]

        used = d.total - d.free
        percent = (used / d.total * 100.0) if d.total else 0.0
        self.usage_bar.setValue(int(percent * 10))
        self.usage_bar.setToolTip(f"已用 {human_size(used)} / 共 {human_size(d.total)}")
        self.lbl_usage.setText(self._usage_text(used, d.total))
        self._render_drive_info(d, st, percent)
        self._sync_session_selection()

        if not same and self._restore_crop_state(d):
            return
        if same and self.cropper.has_image():
            self._update_apply_enabled()
            return
        self._show_drive_preview(d, status)

    def _render_drive_info(self, d: DriveEntry, st: dict, percent: Optional[float] = None) -> None:
        """生成左栏详情；主题切换时也调用它，避免 HTML 颜色停留在旧主题。"""
        if percent is None:
            used = d.total - d.free
            percent = (used / d.total * 100.0) if d.total else 0.0
        is_custom = bool(st["our_autorun"] or st["autorun_icon"] or st["registry"])
        color = self.theme["success"] if is_custom else self.theme["text_dim"]
        has_ico = st["icon_file"]
        ico_mark = "已写入" if has_ico else "未写入"
        ico_color = self.theme["success"] if has_ico else self.theme["text_dim"]
        cfg = []
        if st["our_autorun"] or st["autorun_icon"]:
            cfg.append("autorun")
        if st["registry"]:
            cfg.append("注册表")
        cfg_text = " + ".join(cfg) if cfg else "无"
        label = html.escape(d.label or "（无）")
        status = describe_icon_status_from(st)
        policy = assess_drive_policy(d)
        risk_html = ""
        if policy.level != RiskLevel.NORMAL:
            reasons = html.escape("；".join(policy.reasons))
            risk_html = (
                f'<span style="color:{self.theme["danger"]};">'
                f"风险：{policy.badge} {reasons}</span><br>"
            )
        self.lbl_drive_info.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_drive_info.setText(
            f"卷标：{label}<br>"
            f"类型：{d.type_text}<br>"
            f"文件系统：{html.escape(d.fs or '未知')}<br>"
            f"容量：{human_size(d.total)}<br>"
            f"可用：{human_size(d.free)}（已用 {percent:.1f}%）<br>"
            f'<span style="color:{color};">图标：{status}</span><br>'
            f'<span style="color:{ico_color};">图标文件：{ico_mark}</span><br>'
            f"{risk_html}"
            f"生效方式：{cfg_text}"
        )

    def _save_crop_state(self) -> None:
        """把当前（未保存的）裁剪态写入 SessionStore。"""
        if self._current is None:
            return
        state = self.cropper.get_state()
        if state is None:
            self._session.pop_draft(self._current.identity)
        else:
            self._session.set_draft(
                self._current.identity, DriveDraft.from_state(state)
            )

    def _restore_crop_state(self, entry: "DriveEntry") -> bool:
        """若 SessionStore 有该卷草稿，恢复并返回 True。"""
        draft = self._session.get_draft(entry.identity)
        if draft is None:
            return False
        state = draft.to_state()
        # 多选时样式同步：图片/裁剪按盘恢复，形状/弧度沿用当前全局样式
        state["shape"] = self.cropper.shape()
        state["radius"] = self.slider_radius.value() / 100.0
        self.cropper.set_state(state)
        self.chk_lock.blockSignals(True)
        self.chk_lock.setChecked(self.cropper.is_locked())
        self.chk_lock.blockSignals(False)
        shape = self.cropper.shape()
        btn = self._shape_buttons.get(shape)
        if btn is not None:
            btn.setChecked(True)
        pct = int(round(self.cropper._radius_percent * 100))
        self.slider_radius.blockSignals(True)
        self.slider_radius.setValue(pct)
        self.slider_radius.blockSignals(False)
        self.lbl_radius.setText(f"圆角 {pct}%")
        self._sync_shape_label()
        self._update_radius_enabled()
        self.btn_reset_crop.setEnabled(True)
        self.btn_apply.setEnabled(True)
        self.btn_export.setEnabled(True)
        self.btn_cancel.setEnabled(True)
        self._update_previews()
        self.cropper.setFocus()
        self._update_apply_enabled()
        self.statusBar().showMessage(f"{entry.letter}: 继续编辑未保存的裁剪")
        return True

    def _rename_drive(self) -> None:
        """修改所选磁盘的卷标（写在磁盘自身，换机有效）。"""
        if len(self._selection_drives()) >= 2:
            self._warn("多选不支持改名", "请先单选一个磁盘再修改名称。")
            return
        if self._current is None:
            self._warn("未选择磁盘", "请先在左侧选择一个磁盘。")
            return

        d = self._current
        if not self._entry_identity_ok(d):
            self._warn("磁盘已更换", f"{d.letter}: 当前挂载的不是原来那块磁盘，请刷新盘符后重新选择。")
            self._refresh_drives()
            return
        policy = assess_drive_policy(d)
        if not policy.allow_write:
            self._warn(
                "只读/写保护磁盘",
                f"{d.letter}: 不可写入，已拒绝改名。\n\n"
                + "\n".join(f"· {reason}" for reason in policy.reasons),
            )
            return
        new_label = self.edit_label.text().strip()
        if new_label == (d.label or ""):
            self.statusBar().showMessage("名称没有变化")
            return

        err = validate_label(new_label, d.fs)
        if err:
            self._warn("名称不合法", err)
            return

        if d.drive_type == DRIVE_FIXED or policy.require_confirm:
            risk_note = ""
            if policy.require_confirm:
                risk_note = (
                    "\n\n高危磁盘：" + policy.badge + "\n"
                    + "\n".join(f"· {reason}" for reason in policy.reasons)
                )
            reply = message_question(
                self, "高危磁盘确认" if policy.require_confirm else "确认改名",
                f"确定把 {d.letter}: 的名称从「{d.label or '（无）'}」"
                f"改为「{new_label or '（空）'}」吗？\n\n"
                "改名不影响磁盘数据，但按卷标识别路径的脚本可能需要调整。"
                f"{risk_note}",
                default_no=True,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        try:
            set_volume_label(d.root, new_label)
        except PermissionError:
            self._warn(
                "权限不足",
                "修改卷标需要管理员权限。\n请点右侧「以管理员身份重启」后重试。",
            )
            return
        except OSError as exc:
            if getattr(exc, "errno", 0) == 5:
                self._warn("权限不足", "系统拒绝修改卷标，请以管理员身份运行后重试。")
            else:
                self._warn("改名失败", f"{exc}")
            return

        synced = update_autorun_label(d.root, new_label)
        win32.refresh_shell(d.letter)
        self._refresh_drives()
        self.statusBar().showMessage(f"{d.letter}: 名称已改为「{new_label}」")

        msg = (
            f"{d.letter}: 已重命名为「{new_label or '（空）'}」\n\n"
            "名称写在磁盘内部，换到任何电脑都会显示这个名称，"
            "与本软件无关。"
        )
        if synced:
            msg += "\n\n已同步更新 autorun.inf 中的 Label。"
        message_info(self, "改名成功", msg)

    def _show_drive_preview(self, entry: "DriveEntry", status: Optional[str] = None) -> None:
        """把中间画布切回"该磁盘当前图标"的预览态。"""
        pm = load_drive_icon(entry)
        if status is None:
            status = describe_icon_status(entry.letter, entry.root)
        self.cropper.show_preview(
            pm,
            f"{entry.letter}:  {entry.label or '无卷标'}",
            self._preview_subtitle(entry, status),
        )
        self.btn_reset_crop.setEnabled(False)
        self.btn_apply.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.btn_export.setEnabled(True)
        self._update_radius_enabled()

        if pm.isNull():
            self.preview_256.clear()
        else:
            keep = Qt.AspectRatioMode.KeepAspectRatio
            smooth = Qt.TransformationMode.SmoothTransformation
            self.preview_256.setPixmap(pm.scaled(176, 176, keep, smooth))
        self._sync_shape_label()
        self._update_apply_enabled()

    def _preview_subtitle(self, entry: "DriveEntry", status: str) -> str:
        if self._projects.has_project(entry):
            return (
                f"当前图标：{status}　·　可点「继续修改」微调或「选择图片」替换"
            )
        return f"当前图标：{status}　·　点「选择图片」开始替换"

    # ---------- 图片导入

    def _pick_image(self) -> None:
        if self._io_busy:
            return
        exts = " ".join(f"*{e}" for e in sorted(SUPPORTED_IMAGE_EXT))
        path, _ = QFileDialog.getOpenFileName(
            self, "选择图标源图片", "",
            f"图片文件 ({exts});;所有文件 (*.*)",
        )
        if path:
            self._load_image(path)

    def _on_image_dropped(self, row: int, path: str) -> None:
        """图片拖到某一行：只挂到该盘并选中，不自动写盘。"""
        if row < 0 or row >= len(self._drives):
            return
        self.drive_list.clearSelection()
        self.drive_list.setCurrentRow(row)
        if self._current is None or self._current.identity != self._drives[row].identity:
            self._current = self._drives[row]
        self._load_image(path)
        if self._current is not None and self.cropper.has_image():
            self.statusBar().showMessage(
                f"{self._current.letter}: 已挂载 {os.path.basename(path)}，可继续裁剪后应用"
            )

    def _load_image(self, path: str) -> None:
        if self._io_busy:
            return
        ext = os.path.splitext(path)[1].lower()
        if ext not in SUPPORTED_IMAGE_EXT:
            self._warn("不支持的格式", f"仅支持 PNG / JPG / WEBP / BMP，当前为 {ext or '未知'}。")
            return
        try:
            reader = QImageReader(path)
            reader.setAutoTransform(True)      # 应用 JPEG EXIF 方向
            img = reader.read()
            if img.isNull():
                raise ValueError(reader.errorString() or "图像解码失败")
            self._apply_loaded_qimage(img, os.path.basename(path))
        except Exception as exc:
            self._warn("图片无法读取", f"文件可能已损坏或格式不受支持。\n\n{exc}")

    def _multi_select_hint(self) -> str:
        """多选时导入图片只挂当前焦点盘，给出明确提示。"""
        if len(self.selected_drives()) < 2 or self._current is None:
            return ""
        return (
            f"（当前选中 {len(self.selected_drives())} 个磁盘，"
            f"图片仅挂载到焦点盘 {self._current.letter}:，"
            "如需其他盘请单独点击或拖到对应磁盘行）"
        )

    def _notify_import_target(self, name: str) -> None:
        hint = self._multi_select_hint()
        if hint and self._current is not None:
            self.statusBar().showMessage(
                f"已导入 {name} → 仅挂载到当前焦点盘 {self._current.letter}:{hint}"
            )

    def _apply_loaded_qimage(self, img: QImage, name: str) -> None:
        """把已解码的 QImage 挂到当前裁剪画布，供文件/剪贴板共用。"""
        self.cropper.set_image(img)
        self.btn_reset_crop.setEnabled(True)
        self.btn_apply.setEnabled(True)
        self.btn_export.setEnabled(True)
        self.btn_cancel.setEnabled(True)
        self._update_radius_enabled()
        self.cropper.setFocus()
        self.statusBar().showMessage(
            f"已导入 {name} · {img.width()}×{img.height()}"
        )
        self._notify_import_target(name)
        self._update_previews()
        self._update_apply_enabled()

    def _paste_from_clipboard(self) -> None:
        """Ctrl+V：优先剪贴板位图，其次资源管理器复制的图片文件。"""
        if self._io_busy:
            self.statusBar().showMessage("后台任务执行中，已忽略粘贴")
            return
        mime = QApplication.clipboard().mimeData()
        if mime is None:
            self.statusBar().showMessage("剪贴板中没有可用图片")
            return
        if mime.hasImage():
            raw = mime.imageData()
            img = raw if isinstance(raw, QImage) else QImage(raw)
            if isinstance(img, QImage) and not img.isNull():
                self._apply_loaded_qimage(img, "剪贴板图片")
                return
        if mime.hasUrls():
            for url in mime.urls():
                path = url.toLocalFile()
                if path and os.path.splitext(path)[1].lower() in SUPPORTED_IMAGE_EXT:
                    self._load_image(path)
                    return
        self.statusBar().showMessage("剪贴板中没有可用图片")

    def _reset_crop_clicked(self) -> None:
        if self._io_busy:
            return
        self.cropper._zoom = 1.0
        self.cropper._pan = QPointF(0.0, 0.0)
        self.cropper._reset_crop()
        self.cropper._clamp_crop()
        self.cropper.update()
        self._update_previews()

    def _schedule_previews(self) -> None:
        """拖动/缩放时合并刷新，避免每移动一像素都做一次完整合成。"""
        self._preview_timer.start()

    def _sync_session_style(self) -> None:
        self._session.style = RenderStyle(
            shape=self.cropper.shape(),
            radius_percent=self.slider_radius.value() / 100.0,
            stroke_px=self._stroke_params()[0],
            stroke_color=self._stroke_params()[1],
            shadow=self._shadow_params(),
        )
        self._session.write_registry = self.chk_registry.isChecked()

    def _start_async_preview(self) -> None:
        self._preview_timer.stop()
        state = self.cropper.get_state()
        if state is None:
            return
        self._sync_session_style()
        self._preview_gen += 1
        gen_id = self._preview_gen
        source = state["source_pil"].copy()
        norm = NormalizedCrop(
            state["norm_crop"].x, state["norm_crop"].y,
            state["norm_crop"].w, state["norm_crop"].h,
            state["norm_crop"].zoom, state["norm_crop"].lock_aspect,
        ).clamp()
        task = PreviewTask(gen_id, source, norm, self._session.style)
        task.signals.ready.connect(self._on_preview_ready)
        self._preview_pool.start(task)

    def _on_preview_ready(self, gen_id: int, image: QImage) -> None:
        if gen_id != self._preview_gen:
            return
        self.preview_256.setPixmap(QPixmap.fromImage(image))

    def _update_previews(self) -> None:
        """同步预览入口：首次载入/测试直接调用；同时作废在途异步帧。"""
        self._preview_timer.stop()
        self._preview_gen += 1
        state = self.cropper.get_state()
        if state is None:
            return
        try:
            self._sync_session_style()
            style = self._session.style
            frame = render_icon_pil(state["source_pil"], state["norm_crop"], style, 512)
            if frame is not None:
                self.preview_256.setPixmap(pil_to_qpixmap(resize_rgba(frame, 176)))
        except Exception:
            logging.exception("preview render failed")

    # ---------- 形状交互

    def _on_shape_changed(self, key: str) -> None:
        radius = self.slider_radius.value() / 100.0
        self.cropper.set_shape(key, radius)
        btn = self._shape_buttons.get(key)
        if btn is not None:
            btn.setChecked(True)
        self._update_radius_enabled()
        self._sync_shape_label()
        self._on_preset_controls_changed()

    def _on_radius_changed(self, value: int) -> None:
        self.lbl_radius.setText(f"圆角 {value}%")
        if self.cropper.shape() == SHAPE_ROUNDED:
            self.cropper.set_shape(SHAPE_ROUNDED, value / 100.0)
            self._sync_shape_label()
        self._on_preset_controls_changed()

    def _update_radius_enabled(self) -> None:
        """统一控制编辑类控件的可用性：预览态（未选图）时全部禁用。"""
        cropping = self.cropper.has_image()

        for btn in self._shape_buttons.values():
            btn.setEnabled(cropping)
        self.chk_lock.setEnabled(cropping)
        self.chk_stroke.setEnabled(cropping)
        self.chk_shadow.setEnabled(cropping)

        rounded = self.cropper.shape() == SHAPE_ROUNDED
        radius_on = cropping and rounded
        for w in self._radius_widgets:
            w.setEnabled(radius_on)
        if not cropping:
            radius_tip = "先选一张图片开始编辑"
        elif not rounded:
            radius_tip = "切换到「圆角」形状后可用"
        else:
            radius_tip = ""
        self.slider_radius.setToolTip(radius_tip)
        self.lbl_radius.setToolTip(radius_tip)

        stroke_on = cropping and self.chk_stroke.isChecked()
        for w in self._stroke_widgets:
            w.setEnabled(stroke_on)
            w.setVisible(stroke_on)

        shadow_on = cropping and self.chk_shadow.isChecked()
        for w in self._shadow_widgets:
            w.setEnabled(shadow_on)
            w.setVisible(shadow_on)

    def _repolish_checkboxes(self) -> None:
        for cb in (self.chk_stroke, self.chk_shadow):
            cb.style().unpolish(cb)
            cb.style().polish(cb)
            cb.update()
            cb.repaint()

    def _sync_shape_label(self) -> None:
        if not hasattr(self, "lbl_shape_state"):
            return
        shape = self.cropper.shape()
        if shape == SHAPE_ROUNDED:
            self.lbl_shape_state.setText(f"当前形状：圆角 {self.slider_radius.value()}%")
        else:
            self.lbl_shape_state.setText(f"当前形状：{SHAPE_LABELS[shape]}")

    # ---------- 风格预设

    def _reload_presets(self, select_name: Optional[str] = None) -> None:
        names = self._preset_store.names()
        self.cmb_preset.blockSignals(True)
        self.cmb_preset.clear()
        self.cmb_preset.addItems(names)
        index = self.cmb_preset.findText(select_name) if select_name else 0
        self.cmb_preset.setCurrentIndex(max(0, index))
        self.cmb_preset.blockSignals(False)
        self._preset_locked_name = self.cmb_preset.currentText()
        name = self.cmb_preset.currentText()
        self.btn_preset_delete.setEnabled(not self._preset_store.is_builtin(name))
        if select_name:
            preset = self._preset_store.get(select_name)
            if preset is not None:
                self._apply_preset(preset)
                self._sync_preset_selection()

    def _on_preset_selected(self, index: int) -> None:
        if index < 0:
            return
        name = self.cmb_preset.currentText()
        if name == PRESET_TWEAKED:
            return
        self._preset_locked_name = name
        self._drop_tweaked_item()
        self.btn_preset_delete.setEnabled(not self._preset_store.is_builtin(name))
        preset = self._preset_store.get(name)
        if preset is not None:
            self._apply_preset(preset)

    def _preset_signature(self, preset: StylePreset) -> tuple:
        color = tuple(int(x) for x in preset.stroke_color)
        return (
            preset.shape,
            round(float(preset.radius_percent), 4),
            bool(preset.lock_aspect),
            bool(preset.stroke_enabled),
            int(preset.stroke_px),
            color,
            bool(preset.shadow_enabled),
            int(preset.shadow_angle) % 360,
            int(preset.shadow_dist),
            int(preset.shadow_opacity),
            int(preset.shadow_blur),
            bool(preset.write_registry),
        )

    def _matching_preset(self) -> Optional[str]:
        current = self._preset_signature(self._current_preset(""))
        for name in self._preset_store.names():
            preset = self._preset_store.get(name)
            if preset is None:
                continue
            if self._preset_signature(preset) == current:
                return name
        return None

    def _drop_tweaked_item(self) -> None:
        index = self.cmb_preset.findText(PRESET_TWEAKED)
        if index < 0:
            return
        self.cmb_preset.blockSignals(True)
        self.cmb_preset.removeItem(index)
        if self.cmb_preset.count() > 0:
            name = self._preset_locked_name
            target = self.cmb_preset.findText(name) if name else -1
            self.cmb_preset.setCurrentIndex(target if target >= 0 else 0)
        self.cmb_preset.blockSignals(False)

    def _sync_preset_selection(self) -> None:
        """参数不再匹配当前预设时，显示只读的「（当前已微调）」。"""
        if not hasattr(self, "cmb_preset"):
            return
        matched = self._matching_preset()
        if matched is None:
            index = self.cmb_preset.findText(PRESET_TWEAKED)
            if index < 0:
                self.cmb_preset.blockSignals(True)
                self.cmb_preset.addItem(PRESET_TWEAKED)
                index = self.cmb_preset.findText(PRESET_TWEAKED)
                self.cmb_preset.setCurrentIndex(index)
                self.cmb_preset.blockSignals(False)
            self.btn_preset_delete.setEnabled(False)
            return
        self._drop_tweaked_item()
        self._preset_locked_name = matched
        index = self.cmb_preset.findText(matched)
        if index >= 0 and index != self.cmb_preset.currentIndex():
            self.cmb_preset.blockSignals(True)
            self.cmb_preset.setCurrentIndex(index)
            self.cmb_preset.blockSignals(False)
        self.btn_preset_delete.setEnabled(not self._preset_store.is_builtin(matched))

    def _on_preset_controls_changed(self) -> None:
        if getattr(self, "_preset_syncing", False):
            return
        self._sync_preset_selection()

    def _apply_preset(self, preset: StylePreset) -> None:
        self._preset_syncing = True
        self._preset_locked_name = preset.name
        radius = max(0.0, min(0.5, float(preset.radius_percent)))
        self.cropper.set_shape(preset.shape, radius)
        btn = self._shape_buttons.get(preset.shape)
        if btn is not None:
            btn.setChecked(True)
        self.slider_radius.blockSignals(True)
        self.slider_radius.setValue(int(round(radius * 100)))
        self.slider_radius.blockSignals(False)
        self.lbl_radius.setText(f"圆角 {int(round(radius * 100))}%")

        self.cropper.set_lock_aspect(bool(preset.lock_aspect))
        self.chk_lock.blockSignals(True)
        self.chk_lock.setChecked(bool(preset.lock_aspect))
        self.chk_lock.blockSignals(False)

        self.chk_stroke.blockSignals(True)
        self.chk_stroke.setChecked(bool(preset.stroke_enabled))
        self.chk_stroke.blockSignals(False)
        self.slider_stroke.blockSignals(True)
        self.slider_stroke.setValue(int(preset.stroke_px))
        self.slider_stroke.blockSignals(False)
        self.lbl_stroke.setText(f"{int(preset.stroke_px)} px")
        self._stroke_color = QColor(*preset.stroke_color)
        self._update_stroke_button()

        self.chk_shadow.blockSignals(True)
        self.chk_shadow.setChecked(bool(preset.shadow_enabled))
        self.chk_shadow.blockSignals(False)
        shadow_values = (
            (self.slid_shadow_angle, int(preset.shadow_angle), "°"),
            (self.slid_shadow_dist, int(preset.shadow_dist), "px"),
            (self.slid_shadow_opacity, int(preset.shadow_opacity), "%"),
            (self.slid_shadow_blur, int(preset.shadow_blur), ""),
        )
        for row, (slider, value, suffix) in enumerate(shadow_values):
            slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(False)
            label = self._shadow_widgets[row * 3 + 2]
            label.setText(f"{value}{suffix}")

        self.chk_registry.setChecked(bool(preset.write_registry))
        self._sync_shape_label()
        self._update_radius_enabled()
        self._update_previews()
        if hasattr(self, "_update_resume_visibility"):
            self._update_resume_visibility()
        self._preset_syncing = False
        self.statusBar().showMessage(f"已应用风格预设：{preset.name}")

    def _update_resume_visibility(self) -> None:
        self._sync_resume_button()

    # ---------- 继续修改（工程快照）

    def _resume_drive_project(self) -> None:
        if self._io_busy or self._current is None:
            return
        d = self._current
        project = self._projects.load_project(d)
        if project is None:
            self._warn(
                "没有可继续的工程",
                f"{d.letter}: 没有找到可用的工程快照。\n\n"
                "工程快照存放在软件数据目录，不会写入磁盘根目录。",
            )
            self._sync_resume_button()
            return

        state = {
            "image": pil_to_qimage(project.source_pil),
            "source_pil": project.source_pil,
            "norm_crop": project.norm_crop,
            "zoom": project.zoom,
            "pan": project.pan,
            "shape": project.style.shape,
            "radius": project.style.radius_percent,
            "lock_aspect": project.norm_crop.lock_aspect,
        }
        self.cropper.set_state(state)
        self.chk_lock.blockSignals(True)
        self.chk_lock.setChecked(self.cropper.is_locked())
        self.chk_lock.blockSignals(False)

        preset = StylePreset(
            name="工程快照",
            shape=project.style.shape,
            radius_percent=project.style.radius_percent,
            lock_aspect=project.norm_crop.lock_aspect,
            stroke_enabled=project.stroke_enabled,
            stroke_px=project.style.stroke_px,
            stroke_color=tuple(project.style.stroke_color),
            shadow_enabled=project.shadow_enabled,
            shadow_angle=int(project.style.shadow[1]) if project.style.shadow else 45,
            shadow_dist=int(project.style.shadow[0]) if project.style.shadow else 8,
            shadow_opacity=int(project.style.shadow[2]) if project.style.shadow else 55,
            shadow_blur=int(project.style.shadow[3]) if project.style.shadow else 6,
            write_registry=project.write_registry,
        )
        self._apply_preset(preset)

        self.btn_reset_crop.setEnabled(True)
        self.btn_cancel.setEnabled(True)
        self.btn_apply.setEnabled(True)
        self.btn_export.setEnabled(True)
        self.cropper.setFocus()
        self._save_crop_state()
        self._update_apply_enabled()
        self.statusBar().showMessage(
            f"{d.letter}: 已恢复上次应用前的工程状态，可继续微调"
        )

    def _current_preset(self, name: str) -> StylePreset:
        return StylePreset(
            name=name,
            shape=self.cropper.shape(),
            radius_percent=self.slider_radius.value() / 100.0,
            lock_aspect=self.chk_lock.isChecked(),
            stroke_enabled=self.chk_stroke.isChecked(),
            stroke_px=self.slider_stroke.value(),
            stroke_color=tuple(self._stroke_color.getRgb()),
            shadow_enabled=self.chk_shadow.isChecked(),
            shadow_angle=self.slid_shadow_angle.value(),
            shadow_dist=self.slid_shadow_dist.value(),
            shadow_opacity=self.slid_shadow_opacity.value(),
            shadow_blur=self.slid_shadow_blur.value(),
            write_registry=self.chk_registry.isChecked(),
        )

    def _save_preset(self) -> None:
        current = self.cmb_preset.currentText()
        suggest = "" if self._preset_store.is_builtin(current) else current
        name, ok = input_text(
            self, "保存风格预设", "预设名称：", suggest, "例如：我的常用风格"
        )
        name = (name or "").strip()
        if not ok or not name:
            return
        if self._preset_store.is_builtin(name):
            self._warn("无法覆盖", "内置预设不可覆盖，请换一个名称。")
            return
        existing = self._preset_store.get(name)
        if existing is not None and not existing.builtin:
            reply = message_question(
                self, "覆盖预设",
                f"预设「{name}」已存在，是否覆盖？",
                default_no=True,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        try:
            self._preset_store.save(self._current_preset(name))
        except Exception as exc:
            self._warn("保存失败", str(exc))
            return
        self._reload_presets(select_name=name)

    def _delete_preset(self) -> None:
        name = self.cmb_preset.currentText()
        if not name:
            return
        if self._preset_store.is_builtin(name):
            self._warn("无法删除", "内置默认预设不可删除。")
            return
        reply = message_question(
            self, "删除预设",
            f"确定删除风格预设「{name}」吗？",
            default_no=True,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._preset_store.delete(name)
        self._reload_presets()

    # ---------- 页脚

    def _build_status_footer(self) -> None:
        footer = QWidget()
        footer.setObjectName("FooterBox")
        footer.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        footer.setStyleSheet("background: transparent;")
        footer.setFixedHeight(18)
        lay = QHBoxLayout(footer)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        author = QLabel()
        author.setObjectName("FooterAuthor")
        author.setTextFormat(Qt.TextFormat.RichText)
        author.setFixedHeight(17)
        author.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        author.setText(self._footer_author_html())
        lay.addWidget(author)

        divider = QLabel("|")
        divider.setObjectName("FooterDivider")
        divider.setFixedHeight(17)
        lay.addWidget(divider)

        self.btn_bilibili = QPushButton("BiliBili 主页")
        btn = self.btn_bilibili
        btn.setObjectName("FooterLink")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(BILIBILI_URL)
        btn.setFixedHeight(17)
        btn.clicked.connect(self._open_bilibili)
        lay.addWidget(btn)

        self._footer_box = footer
        self._footer_author = author
        self.statusBar().addPermanentWidget(footer)

    def _footer_author_html(self) -> str:
        accent = self.theme["accent"]
        base = html.escape(APP_AUTHOR.split("|")[0].strip())
        highlight = html.escape(APP_AUTHOR.split("|", 1)[1].strip())
        return (
            f'<span style="color:{self.theme["text_dim"]};">作者 {base} |</span> '
            f'<span style="color:{accent};font-weight:600;">{highlight}</span>'
        )

    def _open_bilibili(self) -> None:
        QDesktopServices.openUrl(QUrl(BILIBILI_URL))
        self.statusBar().showMessage("已在浏览器打开 BiliBili 主页")

    # ---------- 主题

    def _on_theme_changed(self, index: int) -> None:
        self.theme_mode = ("auto", "dark", "light")[max(0, min(2, index))]
        self._apply_theme()

    def _apply_theme(self) -> None:
        if self.theme_mode == "auto":
            self.dark = detect_dark_mode()
        else:
            self.dark = self.theme_mode == "dark"
        self.theme = THEME_DARK if self.dark else THEME_LIGHT

        self.setStyleSheet(build_stylesheet(self.theme))
        for sep in self._separators:
            sep.setStyleSheet(f"background: {self.theme['border']}; border: none;")
        if hasattr(self, "cropper"):
            self.cropper.set_dark(self.dark)
        box = getattr(self, "preview_256", None)
        if box is not None:
            box.set_dark(self.dark)
        combo = getattr(self, "cmb_theme", None)
        if combo is not None:
            combo.set_arrow_color(QColor(self.theme["text_dim"]))
        delegate = getattr(self, "_drive_delegate", None)
        if delegate is not None:
            delegate.set_line_color(
                QColor(255, 255, 255, 40) if self.dark else QColor(140, 145, 155, 70)
            )
            delegate.set_secondary_color(
                QColor(185, 190, 200) if self.dark else QColor(105, 111, 121)
            )
            delegate.set_dark(self.dark)
            delegate.set_accent(QColor(self.theme["accent"]))
            self.drive_list.viewport().update()
        self._apply_titlebar_theme()
        self._update_admin_badge()
        self._update_stroke_button()
        if hasattr(self, "_footer_author"):
            self._footer_author.setText(self._footer_author_html())
        if hasattr(self, "_current") and self._current is not None:
            st = custom_icon_status(self._current.letter, self._current.root)
            self._render_drive_info(self._current, st)

    # ---------- 描边

    def _update_stroke_button(self) -> None:
        if not hasattr(self, "btn_stroke_color"):
            return
        c = self._stroke_color
        lum = (c.red() * 299 + c.green() * 587 + c.blue() * 114) / 1000.0
        border = "#ffffff" if lum < 128 else self.theme["border"]
        self.btn_stroke_color.setStyleSheet(
            f"background: rgba({c.red()}, {c.green()}, {c.blue()}, {c.alpha()}); "
            f"border: 1px solid {border}; border-radius: 6px;"
        )

    def _on_stroke_toggled(self, checked: bool) -> None:
        self._update_radius_enabled()
        self._update_previews()
        self._repolish_checkboxes()
        self._on_preset_controls_changed()

    def _pick_stroke_color(self) -> None:
        original = QColor(self._stroke_color)
        dialog = ColorPickerDialog(original, self)
        dialog.colorPreviewChanged.connect(self._preview_stroke_color)
        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted:
            self._stroke_color = dialog.color()
        else:
            self._stroke_color = original
        self._update_stroke_button()
        self._update_previews()
        self._on_preset_controls_changed()

    def _preview_stroke_color(self, color: QColor) -> None:
        """取色器拖动时只更新临时颜色和预览，确定后才正式保留。"""
        self._stroke_color = QColor(color)
        self._update_stroke_button()
        self._schedule_previews()

    def _on_stroke_width_changed(self, value: int) -> None:
        self.lbl_stroke.setText(f"{value} px")
        if self.chk_stroke.isChecked():
            self._update_previews()

    def _add_shadow_row(self, grid, row, text, lo, hi, value, suffix):
        lbl = QLabel(text)
        lbl.setObjectName("Subtitle")
        lbl.setFixedWidth(30)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(value)
        slider.setEnabled(False)
        value_lbl = QLabel(f"{value}{suffix}")
        value_lbl.setObjectName("Subtitle")
        value_lbl.setFixedWidth(44)
        slider.valueChanged.connect(
            lambda v, sfx=suffix, target=value_lbl: self._on_shadow_changed(v, sfx, target)
        )
        grid.addWidget(lbl, row, 0)
        grid.addWidget(slider, row, 1)
        grid.addWidget(value_lbl, row, 2)
        self._shadow_sliders.append(slider)
        self._shadow_widgets.extend([lbl, slider, value_lbl])
        return slider

    def _on_shadow_toggled(self, checked: bool) -> None:
        self._update_radius_enabled()
        self._update_previews()
        self._repolish_checkboxes()
        self._on_preset_controls_changed()

    def _on_shadow_changed(self, value: int, suffix: str, label) -> None:
        label.setText(f"{value}{suffix}")
        if self.chk_shadow.isChecked():
            self._update_previews()
        self._on_preset_controls_changed()

    def _shadow_params(self):
        if not getattr(self, "chk_shadow", None) or not self.chk_shadow.isChecked():
            return None
        return (
            float(self.slid_shadow_dist.value()),
            float(self.slid_shadow_angle.value()),
            int(self.slid_shadow_opacity.value()),
            float(self.slid_shadow_blur.value()),
        )

    def _stroke_params(self):
        if not self.chk_stroke.isChecked():
            return 0, (255, 255, 255, 255)
        c = self._stroke_color
        return int(self.slider_stroke.value()), (c.red(), c.green(), c.blue(), c.alpha())

    # ---------- 比例锁定 / 取消编辑

    def _on_lock_toggled(self, locked: bool) -> None:
        self.cropper.set_lock_aspect(locked)
        self.statusBar().showMessage(
            "已锁定 1:1：只能拖四角等比缩放" if locked
            else "已解锁：可自由拖动四边调整宽高（输出按裁剪框宽高比生成，不拉伸）"
        )
        self._on_preset_controls_changed()

    def _cancel_edit(self) -> None:
        if self._io_busy or self._current is None:
            return
        self._session.pop_draft(self._current.identity)
        self._show_drive_preview(self._current)
        self.statusBar().showMessage(f"{self._current.letter}: 已取消编辑，返回图标预览")

    # ---------- 应用 / 恢复

    def _admin_badge(self) -> str:
        return "管理员模式" if win32.is_admin() else "普通用户"

    def _entry_identity_ok(self, entry: "DriveEntry") -> bool:
        """校验盘符当前挂载的卷仍是用户选中的那一卷。"""
        if not entry.serial:
            return True
        try:
            _label, _fs, serial = win32.get_volume_info(entry.root)
        except Exception:
            return False
        return bool(serial) and serial == entry.serial

    def _apply_titlebar_theme(self) -> None:
        """让 Windows 标题栏跟随当前主题（含激活/失焦）。"""
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
        except Exception:
            return
        try:
            win32.apply_titlebar_theme(
                hwnd, self.dark,
                self.theme.get("panel", "#ffffff"),
                self.theme.get("text", "#1f2328"),
                self.theme.get("border", ""),
            )
        except Exception:
            pass

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.ActivationChange,
            QEvent.Type.PaletteChange,
        ):
            self._apply_titlebar_theme()

    def _update_admin_badge(self) -> None:
        ok = win32.is_admin()
        color = self.theme["success"] if ok else self.theme["text_dim"]
        self.lbl_admin.setText(f"● {self._admin_badge()}")
        self.lbl_admin.setStyleSheet(f"color: {color}; font-size: 12px;")

    def _write_icon_to(self, entry, pil, shape, radius, stroke_px, stroke_color,
                       shadow, refresh: bool = True) -> dict:
        """兼容旧调用的同步写盘入口；真实事务在 IconWriter。"""
        info = self._writer.write_drive(
            entry, pil,
            RenderStyle(shape=shape, radius_percent=radius, stroke_px=stroke_px,
                        stroke_color=stroke_color, shadow=shadow),
            write_registry=self.chk_registry.isChecked(),
            registry_writer=self._write_registry,
            refresh_shell=lambda letter: win32.refresh_shell(letter),
            refresh=refresh,
        )
        return {
            "ico_path": info.ico_path,
            "inf_path": info.inf_path,
            "reg_msg": info.reg_msg,
            "backup_note": info.backup_note,
        }

    def _crop_from_state(self, state: dict):
        """从新/旧状态读取 NormalizedCrop，兼容 legacy display-coordinate crop。"""
        norm = state.get("norm_crop")
        if isinstance(norm, NormalizedCrop):
            return NormalizedCrop(norm.x, norm.y, norm.w, norm.h,
                                  norm.zoom, norm.lock_aspect).clamp()
        crop = state.get("crop")
        if not isinstance(crop, QRectF):
            return None
        rect = self.cropper._image_rect()
        if rect.isEmpty():
            return None
        return NormalizedCrop(
            (crop.x() - rect.x()) / rect.width(),
            (crop.y() - rect.y()) / rect.height(),
            crop.width() / rect.width(),
            crop.height() / rect.height(),
            float(state.get("zoom", 1.0)),
            bool(state.get("lock_aspect", True)),
        ).clamp()

    def _render_state_base(self, state: dict):
        """纯函数渲染：不切换 cropper，不产生 UI 信号。"""
        image = state.get("image")
        if image is None:
            return None
        crop = self._crop_from_state(state)
        if crop is None:
            return None
        source = state.get("source_pil")
        if source is None:
            source = qimage_to_pil(image)
        return render_cropped_pil(source, crop, 512)

    def _confirm_policy(self, entry: DriveEntry, policy,
                        action: str) -> bool:
        if not policy.require_confirm:
            return True
        reasons = "\n".join(f"· {reason}" for reason in policy.reasons)
        reply = message_question(
            self, "高危磁盘确认",
            f"即将对 {entry.letter}: 执行「{action}」。\n\n"
            f"风险级别：{policy.badge}\n{reasons}\n\n"
            "该盘可能是系统盘或 PE/引导盘；如果盘上已有第三方 autorun.inf，"
            "本工具会先备份再覆盖。\n\n确定继续吗？",
            default_no=True,
        )
        return reply == QMessageBox.StandardButton.Yes

    # ---------- I/O Worker 调度 / 线程安全边界 ----------

    def _set_io_busy(self, busy: bool) -> None:
        self._io_busy = busy
        for widget in (self.btn_apply, self.btn_export, self.btn_restore,
                       self.btn_rename, self.edit_label, self.drive_list,
                       self.btn_refresh, self.btn_pick,
                       self.btn_reset_crop, self.btn_cancel):
            widget.setEnabled(not busy)
        self.btn_elevate.setEnabled(not busy)
        if hasattr(self, "btn_resume_edit"):
            self.btn_resume_edit.setEnabled(not busy)
            self.btn_resume_edit.setVisible(
                not busy and self._projects.has_project(self._current)
                and self._current is not None
            )
        if not busy:
            current = self._current
            cropping = self.cropper.has_image()
            self.edit_label.setEnabled(current is not None)
            self.btn_rename.setEnabled(current is not None)
            self.btn_refresh.setEnabled(True)
            self.btn_pick.setEnabled(True)
            self.btn_reset_crop.setEnabled(cropping)
            self.btn_cancel.setEnabled(cropping)
            self.btn_export.setEnabled(True)
            self.btn_restore.setEnabled(True)
            self._update_apply_enabled()
            self._update_selection_summary()

    def _start_io_worker(self, mode: str, jobs: list, context: dict) -> bool:
        if self._io_thread is not None and self._io_thread.isRunning():
            self.statusBar().showMessage("已有后台任务正在执行")
            return False
        self._io_cancel.clear()
        worker = IOWorker(
            mode, jobs, self._writer, self._io_cancel,
            registry_writer=self._write_registry,
            delete_registry=self._delete_registry,
            refresh_shell=win32.refresh_shell,
            run_ie4uinit=win32.run_ie4uinit,
            project_store=self._projects,
            parent=self,
        )
        self._io_context = context
        worker.progress.connect(self.statusBar().showMessage)
        worker.result.connect(self._on_io_result)
        worker.finished.connect(self._on_io_finished)
        self._io_thread = worker
        self._set_io_busy(True)
        try:
            worker.start()
        except Exception as exc:
            self._io_thread = None
            self._io_context = None
            self._set_io_busy(False)
            self._warn("无法启动后台任务", str(exc))
            return False
        return True

    def _on_io_result(self, result: dict) -> None:
        context = getattr(self, "_io_context", {}) or {}
        mode = result.get("mode")
        self._finishing_io = True
        try:
            if mode == "apply":
                self._finish_apply(result, context)
            elif mode == "restore":
                self._finish_restore(result, context)
            elif mode == "export":
                self._finish_export(result, context)
            elif result.get("fatal"):
                self._warn("后台任务失败", result["fatal"])
        finally:
            self._finishing_io = False
            self._io_context = None

    def _on_io_finished(self) -> None:
        worker = self._io_thread
        self._io_thread = None
        self._set_io_busy(False)
        if worker is not None:
            worker.deleteLater()
        if self._pending_hotplug_refresh:
            self._pending_hotplug_refresh = False
            QTimer.singleShot(0, self._on_hotplug_refresh)

    def cancel_io(self) -> None:
        self._io_cancel.set()
        self.statusBar().showMessage("已请求取消；当前磁盘写完后停止")

    def wait_for_tasks(self, timeout_ms: int = 10000) -> bool:
        """等待预览池与 I/O 线程完成，并处理排队的主线程信号。"""
        deadline = time.monotonic() + max(1, timeout_ms) / 1000.0
        remaining = max(0, int((deadline - time.monotonic()) * 1000))
        self._preview_pool.waitForDone(remaining)
        QApplication.processEvents()
        while time.monotonic() < deadline:
            thread = self._io_thread
            if thread is not None and thread.isRunning():
                thread.wait(50)
            QApplication.processEvents()
            if not self._io_busy and (thread is None or not thread.isRunning()):
                break
            QThread.msleep(5)
        remaining = max(0, int((deadline - time.monotonic()) * 1000))
        self._preview_pool.waitForDone(remaining)
        QApplication.processEvents()
        return not self._io_busy and (
            self._io_thread is None or not self._io_thread.isRunning()
        )

    def _finish_apply(self, result: dict, context: dict) -> None:
        ok = result.get("ok", [])
        failed = list(context.get("failed", [])) + list(result.get("failed", []))
        if result.get("fatal"):
            failed.append(result["fatal"])
        # 工程快照已在 IOWorker 后台保存，这里只更新主线程状态。
        for entry, _info in ok:
            self._session.pop_draft(entry.identity)
        self._refresh_drives(save_current=False)
        current_identity = context.get("current_identity")
        current_ok = any(d.identity == current_identity for d, _info in ok)
        if self._current is not None and (
            current_ok or not context.get("current_had_state")
        ):
            self._show_drive_preview(self._current)

        if len(context.get("targets", [])) == 1 and len(ok) == 1:
            d, info = ok[0]
            shape = context["style"].shape
            shape_name = SHAPE_LABELS[shape]
            if shape == SHAPE_ROUNDED:
                shape_name += f" {round(context['style'].radius_percent * 100)}%"
            detail = (
                f"目标盘符：{d.letter}:\n"
                f"裁剪形状：{shape_name}\n\n"
                f"图标文件：\n{info.ico_path}\n\n"
                f"配置文件：\n{info.inf_path}\n"
            )
            if info.reg_msg:
                detail += f"\n注册表：{info.reg_msg}\n"
            if info.backup_note:
                detail += info.backup_note
            detail += "\n若仍显示旧图标，按 F5 或重新打开资源管理器。"
            self.statusBar().showMessage(f"{d.letter}: 图标已应用")
            if not self._closing:
                message_info(self, "应用成功", detail)
        else:
            msg = "已写入：" + (
                "、".join(f"{d.letter}:" for d, _info in ok) if ok else "无"
            )
            if failed:
                msg += "\n\n失败：\n" + "\n".join(failed)
            self.statusBar().showMessage(
                f"应用完成：成功 {len(ok)} 个，失败 {len(failed)} 个"
            )
            if not self._closing:
                message_info(self, "应用完成", msg)

    def _finish_restore(self, result: dict, context: dict) -> None:
        failed = list(context.get("failed", [])) + list(result.get("failed", []))
        if result.get("fatal"):
            failed.append(result["fatal"])
        if not result.get("ok"):
            detail = result.get("fatal") or ("\n".join(failed) if failed else "操作失败")
            self.statusBar().showMessage("恢复完成：0 个成功")
            if not self._closing:
                message_info(self, "恢复默认图标", detail)
            return

        for d, _info in result["ok"]:
            self._session.pop_draft(d.identity)
        self._refresh_drives(save_current=False)

        if len(result["ok"]) == 1 and context.get("single", True):
            d, info = result["ok"][0]
            self._show_drive_preview(d)
            self.statusBar().showMessage(f"{d.letter}: 已恢复默认图标")
            msg = (
                "已清理：\n\n" + "\n".join(f"· {x}" for x in info["removed"])
                if info["removed"] else "没有需要清理的内容。"
            )
            if info.get("restored_note"):
                msg += info["restored_note"]
            if info.get("reg_denied"):
                msg += (
                    "\n\n注意：注册表项未能删除，需要管理员权限。\n"
                    "请点右侧「以管理员身份重启」后重试。"
                )
            if not self._closing:
                message_info(self, "已恢复默认图标", msg + f"\n\n盘符：{d.letter}:")
            return

        ok = result["ok"]
        letters = "、".join(f"{d.letter}:" for d, _info in ok)
        self.statusBar().showMessage(
            f"恢复完成：成功 {len(ok)} 个，失败 {len(failed)} 个"
        )
        msg = f"已恢复 {len(ok)} 个磁盘：{letters}"
        if failed:
            msg += "\n\n失败/跳过：\n" + "\n".join(f"· {line}" for line in failed)
        reg_denied = [d.letter for d, info in ok if info.get("reg_denied")]
        if reg_denied:
            msg += (
                "\n\n注册表项未能删除：" + "、".join(f"{x}:" for x in reg_denied)
                + "\n需要管理员权限，请「以管理员身份重启」后重试。"
            )
        if not self._closing:
            message_info(self, "批量恢复完成", msg)

    def _finish_export(self, result: dict, context: dict) -> None:
        failed = result.get("failed", [])
        if not result.get("ok"):
            self.statusBar().showMessage("导出失败")
            if not self._closing:
                message_info(
                    self, "导出失败",
                    result.get("fatal") or "\n".join(failed) or "导出失败",
                )
            return
        info = result["ok"][0]
        self.statusBar().showMessage(f"已导出到 {info['folder']}")
        if not self._closing:
            message_info(
                self, "导出成功",
                f"文件夹：\n{info['folder']}\n\n{info['note']}"
                f"icon.ico：{os.path.getsize(info['ico_path']) / 1024:.1f} KB\n"
                f"PNG 数量：{info['png_count']}",
            )

    # ---------- 热插拔 ----------

    def _on_hotplug_refresh(self) -> None:
        if self._io_busy:
            self._pending_hotplug_refresh = True
            return
        self._pending_hotplug_refresh = False
        self._refresh_drives(only_if_changed=True)

    def nativeEvent(self, eventType, message):
        try:
            pointer = int(message)
            if not pointer:
                return False, 0
            msg = wintypes.MSG.from_address(pointer)
            if msg.message == win32.WM_DROPFILES:
                self._handle_wm_dropfiles(int(msg.wParam))
                return True, 0
            if (msg.message == 0x0219
                    and msg.wParam in (0x8000, 0x8004, 0x0007)):
                self._hotplug_timer.start(350)
        except Exception:
            pass
        return False, 0

    def _apply_icon(self) -> None:
        if self._io_busy:
            return
        self._sync_session_selection()
        targets: List[DriveEntry] = list(self._session.selected_drives())
        if self._current is not None and not any(
            d.identity == self._current.identity for d in self._drives
        ):
            targets = [self._current]
        elif not targets and self._current is not None:
            targets = [self._current]

        self._save_crop_state()
        if not targets:
            self._warn("未选择磁盘", "请先在左侧选择一个或多个目标磁盘。")
            return
        has_any_image = self._session.has_applicable_draft(
            [d.identity for d in targets]
        ) or self.cropper.has_image()
        if not has_any_image:
            self._warn("未导入图片", "目标磁盘都没有挂载图片，请先选择或拖入一张图片。")
            return

        current_identity = self._current.identity if self._current is not None else None
        current_had_state = (
            current_identity is not None
            and self._session.get_draft(current_identity) is not None
        )
        style = RenderStyle(
            shape=self.cropper.shape(),
            radius_percent=self.slider_radius.value() / 100.0,
            stroke_px=self._stroke_params()[0],
            stroke_color=self._stroke_params()[1],
            shadow=self._shadow_params(),
        )
        self._session.style = style
        self._session.write_registry = self.chk_registry.isChecked()

        jobs = []
        failed: List[str] = []
        for d in targets:
            if not os.path.exists(d.root):
                failed.append(f"{d.letter}: 磁盘不可用")
                continue
            if not self._entry_identity_ok(d):
                failed.append(f"{d.letter}: 磁盘已更换")
                continue
            policy = assess_drive_policy(d)
            if not policy.allow_write:
                failed.append(
                    f"{d.letter}: 只读/写保护，已拒绝（{'；'.join(policy.reasons)}）"
                )
                continue
            if not self._confirm_policy(d, policy, "应用图标"):
                failed.append(f"{d.letter}: 用户取消高危磁盘操作")
                continue
            draft = self._session.get_draft(d.identity)
            if draft is None:
                failed.append(f"{d.letter}: 没有挂载图片")
                continue
            jobs.append({
                "entry": d,
                "source_pil": draft.ensure_pil().copy(),
                "crop": NormalizedCrop(
                    draft.norm_crop.x, draft.norm_crop.y,
                    draft.norm_crop.w, draft.norm_crop.h,
                    draft.norm_crop.zoom, draft.norm_crop.lock_aspect,
                ).clamp(),
                "zoom": float(draft.zoom),
                "pan": tuple(draft.pan),
                "style": style,
                "stroke_enabled": self.chk_stroke.isChecked(),
                "shadow_enabled": self.chk_shadow.isChecked(),
                "write_registry": self._session.write_registry,
            })

        context = {
            "targets": targets,
            "failed": failed,
            "current_identity": current_identity,
            "current_had_state": current_had_state,
            "style": style,
            "jobs": jobs,
        }
        if not jobs:
            self._finish_apply({"ok": [], "failed": []}, context)
            return
        self._start_io_worker("apply", jobs, context)


    def _export_ico(self) -> None:
        """导出图片文件夹：icon.ico + 16~256 的 PNG 套装（后台写盘）。"""
        if self._io_busy:
            return
        has_image = self.cropper.has_image()
        if not has_image and self._current is None:
            self._warn("未选择磁盘", "先在左侧选一个磁盘，或导入图片后再导出。")
            return
        src = None
        if not has_image:
            candidate = win32.find_drive_icon_file(self._current.root)
            if candidate and self._valid_ico(candidate):
                src = candidate
            if src is None:
                self._warn(
                    "没有可导出的图标",
                    f"{self._current.letter}: 当前是系统默认图标，没有可用的自定义 ico。\n\n"
                    "先「选择图片」生成一个，再导出。",
                )
                return

        base_name = "driveicon"
        if self._current is not None:
            base_name = f"driveicon_{self._current.letter}"
        home = os.path.expanduser("~")
        desktop = os.path.join(home, "Desktop")
        default_dir = self._last_export_dir or (
            desktop if os.path.isdir(desktop) else home
        )
        dialog = ExportDialog(self, default_dir, base_name)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        parent, base_name = dialog.values()
        self._last_export_dir = parent
        try:
            self._settings.setValue("export_dir", parent)
        except Exception:
            pass

        job = {"parent": parent, "base_name": base_name}
        if has_image:
            state = self.cropper.get_state()
            if state is None:
                self._warn("导出失败", "当前没有可导出的图片。")
                return
            job.update({
                "source_pil": state["source_pil"].copy(),
                "crop": NormalizedCrop(
                    state["norm_crop"].x, state["norm_crop"].y,
                    state["norm_crop"].w, state["norm_crop"].h,
                    state["norm_crop"].zoom, state["norm_crop"].lock_aspect,
                ).clamp(),
                "style": RenderStyle(
                    shape=self.cropper.shape(),
                    radius_percent=self.slider_radius.value() / 100.0,
                    stroke_px=self._stroke_params()[0],
                    stroke_color=self._stroke_params()[1],
                    shadow=self._shadow_params(),
                ),
            })
        else:
            job["source_ico"] = src
        self._start_io_worker("export", [job], {})

    @staticmethod
    def _valid_ico(path: str) -> bool:
        if not os.path.exists(path) or os.path.getsize(path) <= 0:
            return False
        try:
            with Image.open(path) as ic:
                return ic.format == "ICO" and bool(ic.ico.sizes())
        except Exception:
            return False

    def _write_registry(self, letter: str, ico_path: str) -> None:
        import winreg

        key_path = f"{DRIVEICONS_REG_PATH}\\{letter.upper()}\\DefaultIcon"
        with winreg.CreateKeyEx(
            winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_WRITE
        ) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f"{ico_path},0")

    def _restore_icon(self) -> None:
        if self._io_busy:
            return
        targets = self.selected_drives() or ([self._current] if self._current else [])
        if not targets:
            self._warn("未选择磁盘", "请先选择一个磁盘。")
            return

        accepted: List[DriveEntry] = []
        skipped: List[str] = []
        risky: List[tuple] = []
        for d in targets:
            if not os.path.exists(d.root):
                skipped.append(f"{d.letter}: 磁盘不可用")
                continue
            if not self._entry_identity_ok(d):
                skipped.append(f"{d.letter}: 磁盘已更换")
                continue
            policy = assess_drive_policy(d)
            if not policy.allow_write:
                skipped.append(
                    f"{d.letter}: 只读/写保护，已拒绝（{'；'.join(policy.reasons)}）"
                )
                continue
            accepted.append(d)
            if policy.require_confirm:
                risky.append((d, policy))

        if not accepted:
            self._warn(
                "恢复默认图标",
                "没有可恢复的目标磁盘。\n\n" + "\n".join(skipped),
            )
            return

        risk_note = ""
        if risky:
            lines = []
            for d, policy in risky:
                lines.append(
                    f"{d.letter}: {policy.badge}（{'；'.join(policy.reasons)}）"
                )
            risk_note = "\n\n高危磁盘：\n" + "\n".join(f"· {line}" for line in lines)

        if len(accepted) == 1:
            d = accepted[0]
            prompt = (
                f"将从 {d.letter}: 删除本工具生成的图标文件、autorun.inf 和注册表配置"
                "（如有），并还原之前备份的第三方 autorun.inf。"
                f"{risk_note}\n\n确定继续吗？"
            )
        else:
            letters = "、".join(f"{d.letter}:" for d in accepted)
            prompt = (
                f"将批量恢复 {len(accepted)} 个磁盘：{letters}\n"
                "每个盘都会删除本工具生成的图标文件、autorun.inf 和注册表配置"
                "（如有），并还原之前备份的第三方 autorun.inf。"
                f"{risk_note}"
            )
            if skipped:
                prompt += "\n\n已跳过：\n" + "\n".join(f"· {s}" for s in skipped)
            prompt += "\n\n确定继续吗？"

        reply = message_question(
            self, "恢复默认图标", prompt, default_no=True,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._start_io_worker(
            "restore", accepted,
            {"entries": accepted, "single": len(accepted) == 1,
             "failed": skipped},
        )

    def _delete_registry(self, letter: str) -> None:
        import winreg

        path = f"{DRIVEICONS_REG_PATH}\\{letter.upper()}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0,
                                winreg.KEY_ALL_ACCESS) as key:
                try:
                    winreg.DeleteKey(key, "DefaultIcon")
                except FileNotFoundError:
                    pass
        except FileNotFoundError:
            return
        # 盘符键下可能还有别的工具写的子键；只删空键，删不掉就保留
        try:
            winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, path)
        except OSError:
            pass

    # ---------- 提权 / 拖拽 / 提示

    def _elevate(self) -> None:
        if relaunch_as_admin():
            QApplication.quit()
        else:
            self._warn("提权失败", "无法启动管理员进程，请右键程序选择「以管理员身份运行」。")

    def keyPressEvent(self, event):
        """窗口级快捷键：不抢输入框的按键，事件到达主窗口时才处理。"""
        if self.cropper.has_image():
            key = event.key()
            if key == Qt.Key.Key_Escape:
                self._cancel_edit()
                event.accept()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._apply_icon()
                event.accept()
                return
            shape_map = {
                Qt.Key.Key_1: SHAPE_SQUARE,
                Qt.Key.Key_2: SHAPE_ROUNDED,
                Qt.Key.Key_3: SHAPE_CIRCLE,
            }
            if key in shape_map and not (
                event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                     | Qt.KeyboardModifier.AltModifier)
            ):
                focus = QApplication.focusWidget()
                if not isinstance(focus, QLineEdit):
                    self._on_shape_changed(shape_map[key])
                    event.accept()
                    return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if self._io_busy:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                p = url.toLocalFile()
                if os.path.splitext(p)[1].lower() in SUPPORTED_IMAGE_EXT:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):
        if self._io_busy:
            event.ignore()
            return
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if os.path.splitext(p)[1].lower() in SUPPORTED_IMAGE_EXT:
                self._load_image(p)
                event.acceptProposedAction()
                return
        event.ignore()

    def _warn(self, title: str, text: str) -> None:
        message_warning(self, title, text)

    # ---------- 未保存更改 / 关闭确认 / Ctrl+V

    def _collect_unsaved_changes(self) -> List[str]:
        """收集关闭窗口前需要提示的未保存内容。"""
        items: List[str] = []
        pending = [
            d for d in self._drives
            if self._session.get_draft(d.identity) is not None
        ]
        if pending:
            letters = "、".join(f"{d.letter}:" for d in pending)
            items.append(
                f"{len(pending)} 个磁盘有未应用的图标编辑（{letters}）"
            )
        if (self._current is not None and self.edit_label.isEnabled()
                and self.edit_label.text() != (self._current.label or "")):
            items.append(
                f"{self._current.letter}: 磁盘名称已修改为"
                f"「{self.edit_label.text()}」但未点击「改名」"
            )
        return items

    def _confirm_close_with_unsaved(self, items: List[str]) -> bool:
        text = "以下内容尚未保存：\n\n" + "\n".join(f"· {i}" for i in items)
        text += "\n\n要继续编辑，还是放弃修改并退出？"
        return message_question(
            self, "有未保存的修改", text, default_no=True
        ) == QMessageBox.StandardButton.Yes

    def keyPressEvent(self, event):
        """窗口级快捷键：不抢输入框的按键，事件到达主窗口时才处理。"""
        paste = (
            event.key() == Qt.Key.Key_V
            and bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        )
        if paste:
            focus = QApplication.focusWidget()
            if isinstance(focus, QLineEdit) or self.edit_label.hasFocus():
                super().keyPressEvent(event)
                return
            self._paste_from_clipboard()
            event.accept()
            return
        if self.cropper.has_image():
            key = event.key()
            if key == Qt.Key.Key_Escape:
                self._cancel_edit()
                event.accept()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._apply_icon()
                event.accept()
                return
            shape_map = {
                Qt.Key.Key_1: SHAPE_SQUARE,
                Qt.Key.Key_2: SHAPE_ROUNDED,
                Qt.Key.Key_3: SHAPE_CIRCLE,
            }
            if key in shape_map and not (
                event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                     | Qt.KeyboardModifier.AltModifier)
            ):
                focus = QApplication.focusWidget()
                if not isinstance(focus, QLineEdit):
                    self._on_shape_changed(shape_map[key])
                    event.accept()
                    return
        super().keyPressEvent(event)
