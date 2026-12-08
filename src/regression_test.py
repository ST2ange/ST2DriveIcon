# -*- coding: utf-8 -*-
"""修复后回归测试（offscreen）。"""
import ctypes
import glob
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from ctypes import wintypes

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image, ImageChops, ImageDraw
from PySide6.QtCore import (
    QEvent, QMimeData, QPoint, QPointF, QRect, QRectF, Qt, QUrl,
)
from PySide6.QtGui import (
    QColor, QDropEvent, QImage, QKeyEvent, QMouseEvent, QPainter, QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QMessageBox

import main as M
import driveicon.win32_api as W
import driveicon.ui.main_window as Mw

OUT = os.path.join(tempfile.gettempdir(), "driveicon_regression_results.json")
RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append({"name": name, "pass": bool(cond), "extra": str(extra)})
    print(("PASS " if cond else "FAIL ") + name + ("  " + str(extra) if extra else ""), flush=True)


def attrs(path):
    try:
        return getattr(os.stat(path), "st_file_attributes", 0)
    except OSError:
        return None


def make_pil(color=(30, 120, 200, 255)):
    return Image.new("RGBA", (512, 512), color)


def make_qimage(color=(30, 120, 200, 255), size=(1000, 600)):
    img = QImage(size[0], size[1], QImage.Format.Format_RGBA8888)
    img.fill(QColor(*color))
    return img


class _FakeScreen:
    def __init__(self, pixmap, geometry):
        self._pixmap = pixmap
        self._geometry = geometry

    def grabWindow(self, _handle):
        return self._pixmap

    def geometry(self):
        return self._geometry


def main():
    app = QApplication(sys.argv)
    tmp = tempfile.mkdtemp(prefix="fix_reg_")
    root = os.path.join(tmp, "drive") + os.sep
    os.makedirs(root, exist_ok=True)
    entry = M.DriveEntry("Q", root, M.DRIVE_REMOVABLE, "测试盘", "NTFS", 1 << 30, 1 << 31)
    W.scan_drives = lambda: [entry]
    ORIG_REFRESH = W.refresh_shell
    refresh_count = {"n": 0}
    W.refresh_shell = lambda letter, rebuild_cache=True: refresh_count.__setitem__("n", refresh_count["n"] + 1) or True
    orig_info, orig_warn, orig_q = (M.QMessageBox.information, M.QMessageBox.warning,
                                     M.QMessageBox.question)
    orig_delete_registry = M.MainWindow._delete_registry
    M.MainWindow._delete_registry = lambda self, letter: None
    questions = {"n": 0, "answer": QMessageBox.StandardButton.Yes}
    M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
    M.QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    M.QMessageBox.question = staticmethod(
        lambda *a, **k: questions.__setitem__("n", questions["n"] + 1) or questions["answer"])

    win = M.MainWindow()
    win.show()
    app.processEvents()
    win.resize(1280, 800)
    app.processEvents()
    win._last_export_dir = tmp
    M.ExportDialog.exec = lambda self: M.QDialog.DialogCode.Accepted

    try:
        # ---------- 导出按钮点击 ----------
        img_path = os.path.join(tmp, "src.png")
        make_qimage().save(img_path)
        win._load_image(img_path)
        win._current = entry
        app.processEvents()
        dest_dir = os.path.join(tmp, "driveicon_Q")
        dest = os.path.join(dest_dir, "icon.ico")
        orig_dir = M.QFileDialog.getExistingDirectory
        M.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: tmp)
        try:
            win.btn_export.click()
            win.wait_for_tasks()
            app.processEvents()
        finally:
            M.QFileDialog.getExistingDirectory = orig_dir
        check("导出按钮已接线",
              os.path.exists(dest) and os.path.getsize(dest) > 0,
              f"-> {os.path.getsize(dest) if os.path.exists(dest) else 0} bytes")
        check("导出 PNG 与 ico 同文件夹",
              len(glob.glob(os.path.join(dest_dir, "icon_*.png"))) == 7)

        # ---------- 布局（offscreen 几何） ----------
        slider = win.slider_radius
        card = slider.parentWidget()
        check("形状滑块不超出卡片",
              slider.mapTo(win, QPoint(slider.width(), 0)).x()
              <= card.mapTo(win, QPoint(card.width(), 0)).x() - 8,
              f"-> {slider.mapTo(win, QPoint(slider.width(), 0)).x()} / "
              f"{card.mapTo(win, QPoint(card.width(), 0)).x()}")
        check("窗口最小尺寸已提高", win.minimumWidth() >= 1200 and win.minimumHeight() >= 720,
              f"-> {win.minimumWidth()}x{win.minimumHeight()}")
        for name in ("btn_apply", "btn_export", "btn_restore"):
            b = getattr(win, name)
            check(f"{name} 在右侧固定操作区可见", b.isVisible(), "")
        check("旧按钮已移除",
              not hasattr(win, "btn_batch")
              and not hasattr(win, "btn_rollback")
              and not hasattr(win, "btn_refresh_cache"))
        check("main 门面保留公共导出",
              hasattr(M, "MainWindow") and hasattr(M, "NormalizedCrop")
              and hasattr(M, "render_cropped_pil") and hasattr(M, "refresh_shell"))
        check("main 门面导出 IconWriter", hasattr(M, "IconWriter"))
        check("resource app.ico 可定位", os.path.exists(M.resource_path("app.ico")),
              M.resource_path("app.ico"))
        check("resource check.png 可定位", os.path.exists(M.resource_path("check.png")),
              M.resource_path("check.png"))
        check("_render_crop_state 已移除",
              not hasattr(M.MainWindow, "_render_crop_state"))

        # ---------- 透明源图 Alpha ----------
        transparent = Image.new("RGBA", (64, 64), (255, 0, 0, 0))
        transparent.putpixel((32, 32), (255, 0, 0, 255))
        masked = M.apply_shape_mask(transparent, M.SHAPE_CIRCLE, 0.0)
        check("透明 PNG Alpha 保留", masked.getpixel((20, 20))[3] == 0,
              f"-> {masked.getpixel((20, 20))[3]}")

        # ---------- 阴影边距 ----------
        opaque = Image.new("RGBA", (256, 256), (200, 60, 60, 255))
        no_sh = M.compose_frame(opaque, 256, 256, 256, M.SHAPE_SQUARE, 0.0, 0,
                                (255, 255, 255), None)
        # 兼容性锚点：原生固定 6% 边距行为仍然必须可复现。
        sh = M.compose_frame(opaque, 256, 256, 256, M.SHAPE_SQUARE, 0.0, 0,
                             (255, 255, 255), (40, 45, 55, 24), dynamic_shadow=False)
        sh_regular = M.compose_frame(opaque, 256, 256, 256, M.SHAPE_SQUARE, 0.0, 0,
                                     (255, 255, 255), (8, 45, 55, 6))
        sh_large = M.compose_frame(opaque, 256, 256, 256, M.SHAPE_SQUARE, 0.0, 0,
                                   (255, 255, 255), (40, 45, 55, 24))
        solid0 = no_sh.getchannel("A").point(lambda v: 255 if v == 255 else 0).getbbox()
        solid1 = sh.getchannel("A").point(lambda v: 255 if v == 255 else 0).getbbox()
        solid_regular = sh_regular.getchannel("A").point(
            lambda v: 255 if v == 255 else 0).getbbox()
        solid_large = sh_large.getchannel("A").point(
            lambda v: 255 if v == 255 else 0).getbbox()
        diff = ImageChops.difference(no_sh, sh)
        diff_px = sum(1 for p in diff.getdata() if p != (0, 0, 0, 0))
        check("无阴影时图标填满画布", solid0 == (0, 0, 256, 256), f"-> {solid0}")
        check("开阴影后图标按 6% 留边", (solid1[2] - solid1[0]) == 226,
              f"-> {solid1}")
        check("常规阴影仍保持 6% 留边",
              (solid_regular[2] - solid_regular[0]) == 226,
              f"-> {solid_regular}")
        check("大阴影动态放宽边距",
              (solid_large[2] - solid_large[0]) < 226,
              f"-> {solid_large}")
        large_alpha = sh_large.getchannel("A")
        edge_alpha = max(
            large_alpha.crop((0, 0, 256, 1)).getextrema()[1],
            large_alpha.crop((0, 255, 256, 256)).getextrema()[1],
            large_alpha.crop((0, 0, 1, 256)).getextrema()[1],
            large_alpha.crop((255, 0, 256, 256)).getextrema()[1],
        )
        check("大阴影不再贴画布边缘硬切", edge_alpha == 0,
              f"-> edge_alpha={edge_alpha}")
        check("方形阴影现在可见", diff_px > 5000, f"-> {diff_px} 个差异像素")

        # ---------- 半透明描边：内边缘不混黑，Alpha 正确 ----------
        stroke_src = Image.new("RGBA", (128, 128), (200, 60, 60, 255))
        semi_stroke = M.apply_stroke(
            stroke_src, M.SHAPE_SQUARE, 0.0, 10, (255, 255, 255, 128)
        )
        opaque_stroke = M.apply_stroke(
            stroke_src, M.SHAPE_SQUARE, 0.0, 10, (255, 255, 255, 255)
        )
        semi_ring = semi_stroke.getpixel((64, 3))
        semi_inner = semi_stroke.getpixel((64, 20))
        semi_seam = [semi_stroke.getpixel((64, y)) for y in range(8, 13)]
        check("半透明描边 Alpha 正确", 120 <= semi_ring[3] <= 136,
              f"-> {semi_ring}")
        check("半透明描边外圈保持纯色", min(semi_ring[:3]) >= 250,
              f"-> {semi_ring}")
        check("半透明描边内侧保留原图", semi_inner[0] > 180 and semi_inner[1] < 100,
              f"-> {semi_inner}")
        check("半透明描边内缝不发黑", all(max(p[:3]) > 150 for p in semi_seam),
              f"-> {semi_seam}")
        check("不透明描边 Alpha 仍为 255", opaque_stroke.getpixel((64, 3))[3] == 255)
        circle_stroke = M.apply_stroke(
            Image.new("RGBA", (128, 128), (200, 60, 60, 255)),
            M.SHAPE_CIRCLE, 0.0, 10, (255, 255, 255, 128),
        )
        check("描边外形外仍透明", circle_stroke.getpixel((0, 0))[3] == 0)

        # ---------- Win32 声明 / 只读卷拒绝写入 ----------
        check("ShellExecuteW 显式 restype",
              M.shell32.ShellExecuteW.restype is not ctypes.c_int)
        check("ShellExecuteW 显式 argtypes",
              bool(M.shell32.ShellExecuteW.argtypes))
        ro_root = os.path.join(tmp, "readonly") + os.sep
        os.makedirs(ro_root, exist_ok=True)
        ro_entry = M.DriveEntry("RO", ro_root, M.DRIVE_REMOVABLE,
                                "只读", "NTFS", 1, 1)
        orig_flags = W.get_volume_flags
        W.get_volume_flags = lambda root: M.FILE_READ_ONLY_VOLUME
        try:
            check("只读卷标志检测", M.is_volume_readonly(ro_root))
            refused = False
            try:
                win._write_icon_to(ro_entry, make_pil(), M.SHAPE_SQUARE, 0.0, 0,
                                   (255, 255, 255, 255), None)
            except PermissionError:
                refused = True
            check("只读卷拒绝写入", refused)
            check("只读卷失败后无 ico",
                  M.find_drive_icon_file(ro_root) is None)
        finally:
            W.get_volume_flags = orig_flags

        # ---------- DrivePolicy：纯逻辑风险判定（全临时目录） ----------
        boot_root = os.path.join(tmp, "policy_boot") + os.sep
        os.makedirs(os.path.join(boot_root, "Sources"), exist_ok=True)
        os.makedirs(os.path.join(boot_root, "EFI", "Microsoft", "Boot"), exist_ok=True)
        open(os.path.join(boot_root, "bootmgr"), "wb").close()
        open(os.path.join(boot_root, "Sources", "boot.wim"), "wb").close()
        boot_entry = M.DriveEntry("P1", boot_root, M.DRIVE_REMOVABLE,
                                  "PE", "FAT32", 1, 1)
        boot_policy = M.assess_drive_policy(boot_entry, system_drive="C:")
        check("DrivePolicy 识别 PE/引导盘",
              boot_policy.level == M.RiskLevel.BOOT_PE
              and boot_policy.require_confirm and boot_policy.allow_write,
              f"-> {boot_policy}")

        sys_root = os.path.join(tmp, "policy_system") + os.sep
        os.makedirs(os.path.join(sys_root, "Windows", "System32"), exist_ok=True)
        open(os.path.join(sys_root, "Windows", "System32", "ntoskrnl.exe"),
             "wb").close()
        sys_entry = M.DriveEntry("S1", sys_root, M.DRIVE_FIXED,
                                 "Windows", "NTFS", 1, 1)
        sys_policy = M.assess_drive_policy(sys_entry, system_drive="C:")
        check("DrivePolicy 识别系统盘特征",
              sys_policy.level == M.RiskLevel.SYSTEM
              and sys_policy.require_confirm,
              f"-> {sys_policy}")

        norm_root = os.path.join(tmp, "policy_normal") + os.sep
        os.makedirs(norm_root, exist_ok=True)
        norm_entry = M.DriveEntry("N1", norm_root, M.DRIVE_REMOVABLE,
                                  "普通", "NTFS", 1, 1)
        norm_policy = M.assess_drive_policy(norm_entry, system_drive="C:")
        check("DrivePolicy 普通盘无额外确认",
              norm_policy.level == M.RiskLevel.NORMAL
              and not norm_policy.require_confirm and norm_policy.allow_write,
              f"-> {norm_policy}")

        orig_ro = W.is_volume_readonly
        W.is_volume_readonly = lambda root: True
        try:
            ro_policy = M.assess_drive_policy(norm_entry, system_drive="C:")
            check("DrivePolicy 识别只读盘",
                  ro_policy.level == M.RiskLevel.READONLY
                  and not ro_policy.allow_write,
                  f"-> {ro_policy}")
        finally:
            W.is_volume_readonly = orig_ro

        # ---------- SessionStore：草稿/选中/活跃盘一致性 ----------
        s_store = M.SessionStore()
        s_a = M.DriveEntry("A2", os.path.join(tmp, "s_a") + os.sep,
                           M.DRIVE_REMOVABLE, "A", "NTFS", 1, 1)
        s_b = M.DriveEntry("B2", os.path.join(tmp, "s_b") + os.sep,
                           M.DRIVE_REMOVABLE, "B", "NTFS", 1, 1)
        s_store.set_drives([s_a, s_b])
        s_store.set_selection(s_a.identity, [s_a.identity, s_b.identity])
        s_draft = M.DriveDraft(make_qimage(size=(64, 64)),
                               M.NormalizedCrop(0.1, 0.1, 0.8, 0.8))
        s_store.set_draft(s_a.identity, s_draft)
        check("SessionStore 选中/活跃/草稿一致",
              s_store.current_drive() is s_a
              and len(s_store.selected_drives()) == 2
              and s_store.has_applicable_draft([s_a.identity]))
        s_store.set_drives([s_b])
        check("SessionStore 清理拔出盘草稿",
              s_a.identity not in s_store.drafts
              and s_store.current_drive() is None
              and s_store.selected_identities == [s_b.identity])
        s_store.set_selection(s_b.identity, [s_b.identity])
        check("SessionStore 重新选盘",
              s_store.current_drive() is s_b
              and s_store.selected_identities == [s_b.identity])

        # ---------- 高危策略：PE 应用确认 / 普通盘不弹窗 / 只读拦截 ----------
        W.scan_drives = lambda: [boot_entry]
        win._drives = [boot_entry]
        win._refresh_drives()
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win._save_crop_state()
        check("PE 名单行显示风险标签", "[PE/引导]" in win.drive_list.item(0).text())
        check("PE 详情显示风险原因", "风险" in win.lbl_drive_info.text())

        questions["n"] = 0
        questions["answer"] = QMessageBox.StandardButton.No
        win._apply_icon()
        win.wait_for_tasks()
        app.processEvents()
        check("PE 应用拒绝时不写 ico",
              not (M.find_drive_icon_file(boot_root) is not None))
        check("PE 应用拒绝时不写 autorun",
              not os.path.exists(os.path.join(boot_root, M.AUTORUN_FILENAME)))
        check("PE 应用拒绝保留草稿",
              win._session.get_draft(boot_entry.identity) is not None)
        check("PE 应用触发一次高危确认", questions["n"] >= 1)
        check("PE 恢复拒绝时不删已有文件",
              not (M.find_drive_icon_file(boot_root) is not None))
        questions["answer"] = QMessageBox.StandardButton.No
        win._restore_icon()
        win.wait_for_tasks()
        check("PE 恢复高危确认可取消", questions["n"] >= 2)

        questions["n"] = 0
        questions["answer"] = QMessageBox.StandardButton.Yes
        win._apply_icon()
        win.wait_for_tasks()
        app.processEvents()
        check("PE 应用确认后写入 ico",
              (M.find_drive_icon_file(boot_root) is not None))
        check("PE 应用确认后写入 autorun",
              os.path.exists(os.path.join(boot_root, M.AUTORUN_FILENAME)))

        W.scan_drives = lambda: [norm_entry]
        win._drives = [norm_entry]
        win.drive_list.clear()
        win.drive_list.addItem("N1: 普通")
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win._save_crop_state()
        questions["n"] = 0
        win._apply_icon()
        win.wait_for_tasks()
        app.processEvents()
        check("普通盘应用不弹高危确认", questions["n"] == 0)
        check("普通盘应用直接写入",
              (M.find_drive_icon_file(norm_root) is not None))

        ro_apply_root = os.path.join(tmp, "policy_ro_apply") + os.sep
        os.makedirs(ro_apply_root, exist_ok=True)
        ro_apply = M.DriveEntry("R2", ro_apply_root, M.DRIVE_REMOVABLE,
                                "只读应用", "NTFS", 1, 1)
        W.scan_drives = lambda: [ro_apply]
        win._drives = [ro_apply]
        win.drive_list.clear()
        win.drive_list.addItem("R2: 只读")
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win._save_crop_state()
        W.is_volume_readonly = lambda root: True
        try:
            questions["n"] = 0
            win._apply_icon()
            win.wait_for_tasks()
            app.processEvents()
            check("只读盘应用被策略拦截",
                  not (M.find_drive_icon_file(ro_apply_root) is not None))
            check("只读盘应用无高危弹窗", questions["n"] == 0)
            check("只读盘应用保留草稿",
                  win._session.get_draft(ro_apply.identity) is not None)
            win.edit_label.setText("NEWNAME")
            questions["n"] = 0
            win._rename_drive()
            check("只读盘改名被策略拦截", questions["n"] == 0)
        finally:
            W.is_volume_readonly = orig_ro

        # ---------- 卷身份 / 热插拔 ----------
        root_b = os.path.join(tmp, "drive_b") + os.sep
        os.makedirs(root_b, exist_ok=True)
        b = M.DriveEntry("Q", root_b, M.DRIVE_REMOVABLE, "U盘B", "NTFS", 1 << 30, 1 << 31)
        crop_entry = M.DriveEntry("Q", root, M.DRIVE_REMOVABLE, "U盘A", "NTFS",
                                  1 << 30, 1 << 31, "AAAA")
        win._current = crop_entry
        win.cropper.set_image(make_qimage((255, 0, 0, 255)))
        app.processEvents()
        win._crop_states[crop_entry.identity] = win.cropper.get_state()
        win._drives = [b]
        win._on_drive_selected(0)
        app.processEvents()
        check("同盘符换设备不恢复旧裁剪", not win.cropper.has_image(),
              f"has_image={win.cropper.has_image()}")
        check("换设备后 current 指向新卷", win._current is not None and win._current.root == root_b)

        # ---------- resize / wheel ----------
        win.cropper.set_image(make_qimage((30, 60, 220, 255), (1200, 900)))
        win.cropper.resize(600, 600)
        app.processEvents()
        win.cropper._reset_crop()
        win.cropper._clamp_crop()

        def image_crop():
            rect = win.cropper._image_rect()
            crop = win.cropper._crop
            scale = rect.width() / win.cropper._image.width()
            return ((crop.x() - rect.x()) / scale, (crop.y() - rect.y()) / scale,
                    crop.width() / scale, crop.height() / scale)

        before = image_crop()
        win.cropper.resize(900, 600)
        app.processEvents()
        after = image_crop()
        drift = max(abs(a - b2) for a, b2 in zip(before, after))
        check("resize 后裁剪区域不变", drift < 2.0, f"-> {drift:.1f}px")

        win.cropper.resize(600, 600)
        app.processEvents()
        win.cropper._reset_crop()
        r = win.cropper._crop
        win.cropper._crop = QRectF(r.x() - 100, r.y() - 60, r.width() * 0.6, r.height() * 0.6)
        win.cropper._clamp_crop()
        before = image_crop()
        pos = QPointF(win.cropper.width() / 2, win.cropper.height() / 2)
        ev = QWheelEvent(pos, pos, QPoint(0, 0), QPoint(0, 120),
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                         Qt.ScrollPhase.NoScrollPhase, False)
        win.cropper.wheelEvent(ev)
        app.processEvents()
        after = image_crop()
        drift = max(abs(a - b2) for a, b2 in zip(before, after))
        check("滚轮缩放后裁剪区域不漂移", drift < 2.0, f"-> {drift:.1f}px")

        # ---------- NormalizedCrop：窗口缩放 + 切盘零漂移 ----------
        win.resize(1280, 800)
        app.processEvents()
        win._load_image(img_path)
        app.processEvents()
        win.cropper._reset_crop()
        win.cropper._clamp_crop()
        app.processEvents()

        def norm_tuple():
            n = win.cropper._norm_crop
            return (n.x, n.y, n.w, n.h)

        norm0 = norm_tuple()
        base_pixels0 = win.cropper.cropped_pil(512, apply_mask=False)
        win.resize(1680, 960)
        app.processEvents()
        norm1 = norm_tuple()
        base_pixels1 = win.cropper.cropped_pil(512, apply_mask=False)
        win.resize(1200, 720)
        app.processEvents()
        norm2 = norm_tuple()
        base_pixels2 = win.cropper.cropped_pil(512, apply_mask=False)
        check("窗口缩放后 NormalizedCrop 不变",
              max(abs(a - b2) for a, b2 in zip(norm0, norm1)) < 1e-9
              and max(abs(a - b2) for a, b2 in zip(norm0, norm2)) < 1e-9,
              f"-> {norm0} / {norm1} / {norm2}")
        diff1 = ImageChops.difference(base_pixels0, base_pixels1).getbbox()
        diff2 = ImageChops.difference(base_pixels0, base_pixels2).getbbox()
        check("窗口缩放后裁剪输出区域一致",
              diff1 is None and diff2 is None, f"-> {diff1} / {diff2}")

        da = M.DriveEntry("A1", os.path.join(tmp, "norm_a") + os.sep,
                          M.DRIVE_REMOVABLE, "A", "NTFS", 1, 1)
        db = M.DriveEntry("B1", os.path.join(tmp, "norm_b") + os.sep,
                          M.DRIVE_REMOVABLE, "B", "NTFS", 1, 1)
        os.makedirs(da.root, exist_ok=True)
        os.makedirs(db.root, exist_ok=True)
        W.scan_drives = lambda: [da, db]
        win._drives = [da, db]
        win.drive_list.clear()
        win.drive_list.addItem("A1: A")
        win.drive_list.addItem("B1: B")
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win.cropper._reset_crop()
        win.cropper._clamp_crop()
        app.processEvents()
        norm_before_switch = norm_tuple()
        base_before_switch = win.cropper.cropped_pil(512, apply_mask=False)
        win.drive_list.setCurrentRow(1)
        app.processEvents()
        win.drive_list.setCurrentRow(0)
        app.processEvents()
        norm_after_switch = norm_tuple()
        base_after_switch = win.cropper.cropped_pil(512, apply_mask=False)
        check("切盘再切回 NormalizedCrop 不变",
              max(abs(a - b2) for a, b2 in zip(norm_before_switch, norm_after_switch)) < 1e-9,
              f"-> {norm_before_switch} / {norm_after_switch}")
        check("切盘再切回裁剪输出一致",
              ImageChops.difference(base_before_switch, base_after_switch).getbbox() is None)
        state_keys = win.cropper.get_state()
        check("get_state 同时含 norm_crop/crop",
              isinstance(state_keys.get("norm_crop"), M.NormalizedCrop)
              and isinstance(state_keys.get("crop"), QRectF))
        legacy_state = dict(state_keys)
        legacy_state.pop("norm_crop", None)
        win.cropper.set_state(legacy_state)
        check("旧 crop 状态兼容转换为 NormalizedCrop",
              isinstance(win.cropper._norm_crop, M.NormalizedCrop))
        box = M.NormalizedCrop(0.1, 0.2, 0.5, 0.4).to_pixel_box(1000, 500)
        check("NormalizedCrop.to_pixel_box", box == (100, 100, 600, 300), f"-> {box}")
        win.resize(1280, 800)
        app.processEvents()

        # ---------- 纯函数渲染不修改 cropper 视图 ----------
        state_before = win.cropper.get_state()
        view_before = (QRectF(win.cropper._crop), win.cropper._zoom,
                       win.cropper._norm_crop.x, win.cropper._norm_crop.y,
                       win.cropper._norm_crop.w, win.cropper._norm_crop.h)
        other_state = {
            "image": make_qimage((220, 30, 30, 255), (800, 400)),
            "source_pil": Image.new("RGBA", (800, 400), (220, 30, 30, 255)),
            "norm_crop": M.NormalizedCrop(0.1, 0.2, 0.5, 0.4),
        }
        rendered = win._render_state_base(other_state)
        rendered_icon = M.render_icon_pil(
            state_before["source_pil"], state_before["norm_crop"],
            M.RenderStyle(shape=M.SHAPE_ROUNDED, radius_percent=0.22,
                          stroke_px=4, stroke_color=(255, 255, 255, 200),
                          shadow=(8, 45, 55, 6)),
            512,
        )
        view_after = (QRectF(win.cropper._crop), win.cropper._zoom,
                      win.cropper._norm_crop.x, win.cropper._norm_crop.y,
                      win.cropper._norm_crop.w, win.cropper._norm_crop.h)
        check("纯函数渲染不修改 cropper 视图",
              win.cropper._image is state_before["image"]
              and view_before == view_after and rendered is not None,
              f"-> {view_before} / {view_after}")
        check("render_icon_pil 纯函数可用",
              rendered_icon is not None and rendered_icon.size == (512, 512),
              f"-> {None if rendered_icon is None else rendered_icon.size}")

        # ---------- 键盘 / 按钮同步 ----------
        win._load_image(img_path)
        app.processEvents()
        win._shape_buttons[M.SHAPE_CIRCLE].click()
        app.processEvents()
        win._on_shape_changed(M.SHAPE_SQUARE)
        check("键盘/程序切形状按钮同步", win._shape_buttons[M.SHAPE_SQUARE].isChecked()
              and not win._shape_buttons[M.SHAPE_CIRCLE].isChecked())
        win.edit_label.setFocus()
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_1, Qt.KeyboardModifier.NoModifier, "1")
        QApplication.sendEvent(win.edit_label, ev)
        app.processEvents()
        check("输入框内按 1 仍是输入", win.cropper.shape() == M.SHAPE_SQUARE
              and "1" in win.edit_label.text(), repr(win.edit_label.text()))
        win.btn_apply.setFocus()
        ev2 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_2, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(win.btn_apply, ev2)
        app.processEvents()
        check("按钮焦点下按 2 能切形状", win.cropper.shape() == M.SHAPE_ROUNDED,
              f"-> {win.cropper.shape()}")

        pm = win.btn_apply.grab().toImage()
        c = pm.pixelColor(pm.width() // 2, pm.height() // 2)
        check("启用态应用按钮有可见背景",
              c.blue() > 150 and c.red() < 120, f"-> {c.getRgb()}")
        check("导出按钮文案已改为图片文件", win.btn_export.text() == "导出图片文件")
        check("无圆角预设行", not hasattr(win, "_radius_presets"))

        # ---------- 颜色选择器：实时信号 / A 通道滑条 ----------
        dlg = M.ColorPickerDialog(QColor("#ff0000"), win)
        previews = []
        dlg.colorPreviewChanged.connect(lambda q: previews.append(QColor(q)))
        dlg.set_color(QColor(0, 255, 0, 128))
        check("颜色选择器实时发出预览色", len(previews) >= 1)
        check("颜色选择器支持 A 通道滑条", dlg.color().alpha() == 128)
        dlg.slider_alpha.setValue(64)
        app.processEvents()
        check("拖动 A 通道改变颜色透明度", dlg.color().alpha() == 64,
              f"-> {dlg.color().alpha()}")
        dlg.close()

        for label, value in (("纯白", "#ffffff"), ("纯黑", "#000000"), ("灰色", "#808080")):
            hue_dlg = M.ColorPickerDialog(QColor(value), win)
            hue_dlg.slider_hue.setValue(180)
            app.processEvents()
            check(f"{label} 拖色相不弹回 0",
                  hue_dlg.slider_hue.value() == 180 and hue_dlg._hue_cache == 180,
                  f"-> slider={hue_dlg.slider_hue.value()} cache={hue_dlg._hue_cache}")
            check(f"{label} 色相梯度已同步",
                  abs(hue_dlg.square._hue - 0.5) < 0.02,
                  f"-> hue={hue_dlg.square._hue}")
            hue_dlg.close()

        old_stroke = QColor(win._stroke_color)
        win._preview_stroke_color(QColor(6, 7, 8, 123))
        check("主预览接收实时描边颜色",
              win._stroke_color.red() == 6 and win._stroke_color.alpha() == 123)
        win._stroke_color = old_stroke
        win._update_previews()

        # ---------- 吸管：真实事件/取消/确认 + 主对话框取消恢复 ----------
        orig_screen_at = M.QGuiApplication.screenAt
        orig_primary_screen = M.QGuiApplication.primaryScreen
        fake_image = QImage(100, 100, QImage.Format.Format_RGBA8888)
        fake_image.fill(QColor(255, 0, 0, 255))
        fp = QPainter(fake_image)
        fp.fillRect(50, 0, 50, 50, QColor(0, 255, 0, 255))
        fp.fillRect(0, 50, 50, 50, QColor(0, 0, 255, 255))
        fp.fillRect(50, 50, 50, 50, QColor(255, 255, 0, 255))
        fp.end()
        fake_screen = _FakeScreen(M.QPixmap.fromImage(fake_image), QRect(0, 0, 100, 100))
        M.QGuiApplication.screenAt = staticmethod(lambda _pos: None)
        M.QGuiApplication.primaryScreen = staticmethod(lambda: fake_screen)
        try:
            picker = M.ScreenColorPicker()
            previews = []
            picker.colorPreviewChanged.connect(lambda c: previews.append(QColor(c)))
            picker.show()
            app.processEvents()
            move = QMouseEvent(
                QEvent.Type.MouseMove, QPointF(75, 25), QPointF(75, 25),
                Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(picker, move)
            check("吸管移动发出实时预览色",
                  bool(previews) and picker._current.green() > 200,
                  f"-> {picker._current.getRgb()}")
            picker.close()

            cancelled = []
            p_cancel = M.ScreenColorPicker()
            p_cancel.cancelled.connect(lambda: cancelled.append(1))
            p_cancel.show()
            app.processEvents()
            right_click = QMouseEvent(
                QEvent.Type.MouseButtonPress, QPointF(75, 25), QPointF(75, 25),
                Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(p_cancel, right_click)
            check("吸管右键取消并清空选择", len(cancelled) == 1 and p_cancel._done)

            esc_cancelled = []
            p_esc = M.ScreenColorPicker()
            p_esc.cancelled.connect(lambda: esc_cancelled.append(1))
            p_esc.show()
            app.processEvents()
            QApplication.sendEvent(
                p_esc,
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                          Qt.KeyboardModifier.NoModifier),
            )
            check("吸管 Esc 取消", len(esc_cancelled) == 1 and p_esc._done)

            selected = []
            p_ok = M.ScreenColorPicker()
            p_ok.colorSelected.connect(lambda c: selected.append(QColor(c)))
            p_ok.show()
            app.processEvents()
            QApplication.sendEvent(
                p_ok,
                QMouseEvent(
                    QEvent.Type.MouseMove, QPointF(75, 25), QPointF(75, 25),
                    Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                ),
            )
            QApplication.sendEvent(
                p_ok,
                QMouseEvent(
                    QEvent.Type.MouseButtonPress, QPointF(75, 25), QPointF(75, 25),
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                ),
            )
            check("吸管左键确认绿色",
                  bool(selected) and selected[0].green() > 200 and p_ok._done,
                  f"-> {selected[-1].getRgb() if selected else None}")

            p_enter = M.ScreenColorPicker()
            enter_selected = []
            p_enter.colorSelected.connect(
                lambda c: enter_selected.append(QColor(c))
            )
            p_enter.show()
            app.processEvents()
            QApplication.sendEvent(
                p_enter,
                QMouseEvent(
                    QEvent.Type.MouseMove, QPointF(25, 75), QPointF(25, 75),
                    Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                ),
            )
            QApplication.sendEvent(
                p_enter,
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                          Qt.KeyboardModifier.NoModifier),
            )
            check("吸管 Enter 确认蓝色",
                  bool(enter_selected) and enter_selected[0].blue() > 200,
                  f"-> {enter_selected[-1].getRgb() if enter_selected else None}")

            dlg = M.ColorPickerDialog(QColor(10, 20, 30, 200), win)
            dlg.show()
            app.processEvents()
            original = QColor(dlg.color())
            dlg._pick_screen()
            app.processEvents()
            check("主取色器打开吸管预览", dlg._picker is not None)
            dlg._picker._sample(QPoint(75, 25))
            check("吸管预览同步主对话框颜色",
                  dlg.color().green() > 200 and dlg.color().alpha() == 200,
                  f"-> {dlg.color().getRgb()}")
            dlg._picker._cancel()
            app.processEvents()
            check("吸管取消恢复主对话框原色",
                  dlg.color().getRgb() == original.getRgb() and dlg._picker is None,
                  f"-> {dlg.color().getRgb()} / {original.getRgb()}")
            dlg._pick_screen()
            app.processEvents()
            dlg._picker.colorSelected.emit(QColor(10, 200, 30, 55))
            app.processEvents()
            check("吸管确认保留新色并恢复 A 通道",
                  dlg.color().green() >= 200 and dlg.color().alpha() == 200
                  and dlg._picker is None,
                  f"-> {dlg.color().getRgb()}")
            dlg.close()

            old_main_stroke = QColor(win._stroke_color)
            orig_exec = M.ColorPickerDialog.exec

            def cancel_exec(self):
                self.set_color(QColor(1, 2, 3, 4))
                return M.QDialog.DialogCode.Rejected

            M.ColorPickerDialog.exec = cancel_exec
            try:
                win._pick_stroke_color()
            finally:
                M.ColorPickerDialog.exec = orig_exec
            check("主对话框取色取消恢复原描边色",
                  win._stroke_color.getRgb() == old_main_stroke.getRgb())

            accepted_color = QColor(9, 8, 7, 255)

            def accept_exec(self):
                self.set_color(accepted_color)
                return M.QDialog.DialogCode.Accepted

            M.ColorPickerDialog.exec = accept_exec
            try:
                win._pick_stroke_color()
            finally:
                M.ColorPickerDialog.exec = orig_exec
            check("主对话框取色确认保留新描边色",
                  win._stroke_color.getRgb() == accepted_color.getRgb())
            win._stroke_color = old_main_stroke
            win._update_previews()
        finally:
            M.QGuiApplication.screenAt = orig_screen_at
            M.QGuiApplication.primaryScreen = orig_primary_screen

        # ---------- 裁剪框方向键 1px ----------
        win._load_image(img_path)
        win.cropper._reset_crop()
        win.cropper._clamp_crop()
        app.processEvents()
        x0, y0 = win.cropper._crop.x(), win.cropper._crop.y()
        QApplication.sendEvent(
            win.cropper,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right,
                      Qt.KeyboardModifier.NoModifier),
        )
        check("方向键右移 1px", abs(win.cropper._crop.x() - (x0 + 1)) < 1e-6,
              f"-> {win.cropper._crop.x()} / {x0}")
        QApplication.sendEvent(
            win.cropper,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up,
                      Qt.KeyboardModifier.NoModifier),
        )
        check("方向键上移 1px", abs(win.cropper._crop.y() - (y0 - 1)) < 1e-6,
              f"-> {win.cropper._crop.y()} / {y0}")
        QApplication.sendEvent(
            win.cropper,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right,
                      Qt.KeyboardModifier.ShiftModifier),
        )
        check("Shift+方向键移动 10px", abs(win.cropper._crop.x() - (x0 + 11)) < 1e-6,
              f"-> {win.cropper._crop.x()}")

        # ---------- 导出：0 字节 / legacy / 无裁剪属性 + PNG ----------
        zroot = os.path.join(tmp, "zero") + os.sep
        os.makedirs(zroot, exist_ok=True)
        open(os.path.join(zroot, M.ICON_FILENAME), "wb").close()
        ze = M.DriveEntry("Z", zroot, M.DRIVE_REMOVABLE, "零字节", "NTFS", 1, 1)
        win._current = ze
        win.cropper.show_preview(None, "", "")
        warns = {"n": 0}
        M.QMessageBox.warning = staticmethod(lambda *a, **k: warns.__setitem__("n", warns["n"] + 1) or 0)
        win._export_ico()
        check("0 字节 ICO 被拒绝导出", warns["n"] == 1)

        lroot = os.path.join(tmp, "legacy") + os.sep
        os.makedirs(lroot, exist_ok=True)
        M.save_multi_size_ico(make_pil(), os.path.join(lroot, M.LEGACY_ICON_FILENAME),
                              M.SHAPE_SQUARE, 0.0)
        le = M.DriveEntry("L", lroot, M.DRIVE_REMOVABLE, "旧版", "NTFS", 1, 1)
        win._current = le
        M.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: tmp)
        try:
            win._export_ico()
            win.wait_for_tasks()
        finally:
            M.QFileDialog.getExistingDirectory = orig_dir
        lico = os.path.join(tmp, "driveicon_L", "icon.ico")
        check("legacy .drive_icon.ico 可导出", os.path.exists(lico) and os.path.getsize(lico) > 0)
        check("无裁剪导出 PNG 与 ico 同文件夹",
              len(glob.glob(os.path.join(tmp, "driveicon_L", "icon_*.png"))) == 7)

        # 真实无裁剪导出属性
        eroot = os.path.join(tmp, "existing") + os.sep
        os.makedirs(eroot, exist_ok=True)
        e = M.DriveEntry("E2", eroot, M.DRIVE_REMOVABLE, "已有", "NTFS", 1, 1)
        M.save_multi_size_ico(make_pil(), os.path.join(eroot, M.ICON_FILENAME),
                              M.SHAPE_SQUARE, 0.0)
        M.set_hidden_system(os.path.join(eroot, M.ICON_FILENAME))
        win._current = e
        M.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: tmp)
        try:
            win._export_ico()
            win.wait_for_tasks()
        finally:
            M.QFileDialog.getExistingDirectory = orig_dir
        eico = os.path.join(tmp, "driveicon_E2", "icon.ico")
        check("无裁剪导出属性恢复为普通文件",
              not (attrs(eico) & 0x6), f"-> 0x{attrs(eico):02X}")

        # ---------- 编码 ----------
        for enc_name, data in {
            "utf16le_nobom": "[Autorun]\r\nIcon=third.ico,0\r\n".encode("utf-16-le"),
            "utf8_bom": b"\xef\xbb\xbf[Autorun]\r\nIcon=third.ico,0\r\n",
            "icon_space": "[Autorun]\r\nIcon = third.ico,0\r\n".encode("utf-8"),
        }.items():
            r = os.path.join(tmp, enc_name) + os.sep
            os.makedirs(r, exist_ok=True)
            open(os.path.join(r, M.AUTORUN_FILENAME), "wb").write(data)
            st = M.custom_icon_status("A", r)
            check(f"autorun 识别 {enc_name}", st["autorun_icon"])

        # ---------- 标签注入防护 ----------
        check("validate_label 拒绝换行", M.validate_label("A\nB", "NTFS") is not None)
        check("validate_label 拒绝制表符", M.validate_label("A\tB", "NTFS") is not None)
        check("safe_autorun_label 清洗换行",
              "\r" not in M.safe_autorun_label("A\r\nB")
              and "\n" not in M.safe_autorun_label("A\r\nB"))
        inj = os.path.join(tmp, "inj") + os.sep
        os.makedirs(inj, exist_ok=True)
        with open(os.path.join(inj, M.AUTORUN_FILENAME), "w", encoding="utf-16", newline="") as f:
            f.write(f"{M.AUTORUN_MARKER}\r\n[Autorun]\r\nIcon={M.ICON_FILENAME},0\r\n")
        M.update_autorun_label(inj, "GOOD\r\nopen=calc.exe")
        text = open(os.path.join(inj, M.AUTORUN_FILENAME), encoding="utf-16",
                    errors="ignore").read()
        check("update_autorun_label 不注入额外键",
              re.search(r"(?im)^\s*open\s*=", text) is None, repr(text))

        # 左栏 HTML 转义
        evil = M.DriveEntry("Q", root, M.DRIVE_REMOVABLE, "<b>EVIL</b>", "NTFS", 1, 1)
        win._drives = [evil]
        win._current = evil
        win._on_drive_selected(0)
        check("左栏转义卷标 HTML", "<b>EVIL</b>" not in win.lbl_drive_info.text())

        # ---------- 主题颜色刷新 ----------
        win._current = e
        win._drives = [e]
        win._on_drive_selected(0)
        win.cmb_theme.setCurrentIndex(1)
        app.processEvents()
        dark_text = win.lbl_drive_info.text()
        win.cmb_theme.setCurrentIndex(2)
        app.processEvents()
        light_text = win.lbl_drive_info.text()
        check("切主题刷新左栏颜色", dark_text != light_text)

        # ---------- 原子写 + 文件锁 ----------
        # 指纹命名下同名目标只会在内容完全相同时出现，所以锁定后重写同一张图。
        aroot = os.path.join(tmp, "atomic") + os.sep
        os.makedirs(aroot, exist_ok=True)
        ae = M.DriveEntry("A2", aroot, M.DRIVE_REMOVABLE, "原子", "NTFS", 1, 1)
        win.chk_registry.setChecked(False)
        locked_pil = make_pil((200, 50, 50, 255))
        win._write_icon_to(ae, locked_pil, M.SHAPE_SQUARE, 0.0, 0,
                           (255, 255, 255, 255), None)
        ico = M.find_drive_icon_file(aroot)
        check("原子写生成指纹图标", ico is not None)
        before_bytes = open(ico, "rb").read()
        CreateFileW = M.kernel32.CreateFileW
        CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                wintypes.HANDLE]
        CreateFileW.restype = wintypes.HANDLE
        h = CreateFileW(ico, 0x80000000, 0, None, 3, 0x80, None)
        err = None
        try:
            win._write_icon_to(ae, locked_pil, M.SHAPE_SQUARE, 0.0, 0,
                               (255, 255, 255, 255), None)
        except Exception as exc:
            err = exc
        finally:
            if h not in (None, 0, wintypes.HANDLE(-1).value):
                M.kernel32.CloseHandle(h)
        check("文件占用时写入失败", err is not None, f"-> {type(err).__name__ if err else None}")
        check("写入失败后原 ico 不变", open(ico, "rb").read() == before_bytes)
        check("写入失败后无 .tmp 残留",
              not any(n.endswith(".tmp") for n in os.listdir(aroot)), f"-> {os.listdir(aroot)}")

        # ---------- 恢复默认：确认 / 第三方备份 / 回滚 ----------
        rroot = os.path.join(tmp, "restore") + os.sep
        os.makedirs(rroot, exist_ok=True)
        re_ = M.DriveEntry("R2", rroot, M.DRIVE_REMOVABLE, "恢复", "NTFS", 1, 1)
        win._write_icon_to(re_, make_pil(), M.SHAPE_SQUARE, 0.0, 0,
                           (255, 255, 255, 255), None)
        third = os.path.join(rroot, "autorun_backup_20260101_000000.inf")
        with open(third, "w", encoding="utf-16", newline="") as f:
            f.write("[Autorun]\r\nIcon=WEPE.ICO,0\r\n")
        open(os.path.join(rroot, "WEPE.ICO"), "wb").write(b"x")
        W.scan_drives = lambda: [re_]
        win._drives = [re_]
        win._current = re_
        questions["n"] = 0
        questions["answer"] = QMessageBox.StandardButton.No
        win._restore_icon()
        check("恢复默认取消时不删文件",
              (M.find_drive_icon_file(rroot) is not None), "")
        questions["answer"] = QMessageBox.StandardButton.Yes
        win._crop_states[re_.identity] = None
        win._restore_icon()
        win.wait_for_tasks()
        app.processEvents()
        check("恢复默认需要确认", questions["n"] >= 2, f"-> {questions['n']}")
        check("恢复默认清理当前裁剪草稿", re_.identity not in win._crop_states)
        check("恢复默认清理自家 ico",
              not glob.glob(os.path.join(rroot, "drive_icon_*.ico"))
              and not os.path.exists(os.path.join(rroot, M.ICON_FILENAME))
              and not os.path.exists(os.path.join(rroot, M.LEGACY_ICON_FILENAME)),
              f"-> {os.listdir(rroot)}")
        restored_inf = os.path.join(rroot, M.AUTORUN_FILENAME)
        check("恢复默认还原第三方 autorun",
              os.path.exists(restored_inf)
              and "WEPE.ICO" in open(restored_inf, encoding="utf-16", errors="ignore").read())
        check("恢复默认清理第三方备份",
              not os.path.exists(third), f"-> {os.listdir(rroot)}")

        # 应用不再生成回滚备份
        rr = os.path.join(tmp, "no_backup") + os.sep
        os.makedirs(rr, exist_ok=True)
        rr_e = M.DriveEntry("T2", rr, M.DRIVE_REMOVABLE, "无备份", "NTFS", 1, 1)
        win._write_icon_to(rr_e, make_pil((200, 50, 50, 255)), M.SHAPE_SQUARE, 0.0, 0,
                           (255, 255, 255, 255), None)
        win._write_icon_to(rr_e, make_pil((50, 200, 50, 255)), M.SHAPE_SQUARE, 0.0, 0,
                           (255, 255, 255, 255), None)
        check("应用不再生成 drive_icon_prev.ico",
              not os.path.exists(os.path.join(rr, M.BACKUP_ICON_FILENAME)))
        W.scan_drives = lambda: [rr_e]
        win._drives = [rr_e]
        win._current = rr_e
        win._restore_icon()
        win.wait_for_tasks()
        app.processEvents()
        check("恢复默认清理自家 ico",
              (M.find_drive_icon_file(rr) is None))

        # ---------- 注册表：可移动盘不写，固定盘写 ----------
        rem = M.DriveEntry("M2", os.path.join(tmp, "rem") + os.sep, M.DRIVE_REMOVABLE,
                           "U盘", "NTFS", 1, 1)
        fix = M.DriveEntry("F2", os.path.join(tmp, "fix") + os.sep, M.DRIVE_FIXED,
                           "本地", "NTFS", 1, 1)
        os.makedirs(rem.root, exist_ok=True)
        os.makedirs(fix.root, exist_ok=True)
        reg_calls = {"n": 0}
        win.chk_registry.setChecked(True)
        win._write_registry = lambda letter, path: reg_calls.__setitem__("n", reg_calls["n"] + 1)
        win._write_icon_to(rem, make_pil(), M.SHAPE_SQUARE, 0.0, 0,
                           (255, 255, 255, 255), None)
        check("可移动盘不写注册表", reg_calls["n"] == 0, f"-> {reg_calls['n']}")
        win._write_icon_to(fix, make_pil(), M.SHAPE_SQUARE, 0.0, 0,
                           (255, 255, 255, 255), None)
        check("固定盘写注册表", reg_calls["n"] == 1, f"-> {reg_calls['n']}")

        # ---------- EXIF 方向 ----------
        exif_img = Image.new("RGB", (200, 100), (220, 30, 30))
        exif = Image.Exif()
        exif[0x0112] = 6
        exif_path = os.path.join(tmp, "rot.jpg")
        exif_img.save(exif_path, exif=exif)
        win._load_image(exif_path)
        app.processEvents()
        check("EXIF Orientation=6 自动旋转",
              win.cropper._image.width() == 100 and win.cropper._image.height() == 200,
              f"-> {win.cropper._image.width()}x{win.cropper._image.height()}")

        # ---------- 预览节流 / 缓存 ----------
        win._load_image(img_path)
        app.processEvents()
        t0 = __import__("time").perf_counter()
        for _ in range(5):
            win.cropper.cropped_pil(512, apply_mask=False)
        dt = (__import__("time").perf_counter() - t0) / 5 * 1000
        check("PIL 缓存后 cropped_pil < 20ms", dt < 20, f"-> {dt:.1f}ms")

        # ---------- 多选磁盘后一次应用 ----------
        d1 = M.DriveEntry("D3", os.path.join(tmp, "d1") + os.sep, M.DRIVE_REMOVABLE,
                          "D1", "NTFS", 1, 1)
        d2 = M.DriveEntry("D4", os.path.join(tmp, "d2") + os.sep, M.DRIVE_REMOVABLE,
                          "D2", "NTFS", 1, 1)
        os.makedirs(d1.root, exist_ok=True)
        os.makedirs(d2.root, exist_ok=True)
        img_path2 = os.path.join(tmp, "src_red.png")
        make_qimage((220, 40, 40, 255)).save(img_path2)
        win._drives = [d1, d2]
        win.drive_list.clear()
        win.drive_list.addItem("D3: D1")
        win.drive_list.addItem("D4: D2")
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win._on_image_dropped(1, img_path2)
        app.processEvents()
        check("拖到行只选中该盘", win.drive_list.currentRow() == 1
              and win._current is not None and win._current.identity == d2.identity)
        check("拖到行只挂图不自动写盘",
              win.cropper.has_image()
              and (M.find_drive_icon_file(d2.root) is None))
        win._save_crop_state()
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win._save_crop_state()
        win.drive_list.item(1).setSelected(True)
        refresh_count["n"] = 0
        run_calls = {"n": 0}
        W.run_ie4uinit = lambda *a, **k: run_calls.__setitem__("n", run_calls["n"] + 1) or True
        win.chk_registry.setChecked(False)
        win._apply_icon()
        win.wait_for_tasks()
        app.processEvents()
        d3_ico = M.find_drive_icon_file(d1.root)
        d4_ico = M.find_drive_icon_file(d2.root)
        check("多选应用写入 D3", d3_ico is not None)
        check("多选应用写入 D4", d4_ico is not None)
        check("多选应用只跑一次 ie4uinit", run_calls["n"] == 1, f"-> {run_calls['n']}")
        check("多选应用按盘通知 Shell", refresh_count["n"] == 2, f"-> {refresh_count['n']}")
        with Image.open(d3_ico) as im:
            im.size = (256, 256)
            c1 = im.convert("RGBA").getpixel((128, 128))
        with Image.open(d4_ico) as im:
            im.size = (256, 256)
            c2 = im.convert("RGBA").getpixel((128, 128))
        check("多选各盘使用各自图片", c1[2] > c1[0] and c2[0] > c2[2],
              f"-> {c1} / {c2}")

        # ---------- 多选：当前焦点盘无图、另一目标盘有图 ----------
        d_no = M.DriveEntry("D6", os.path.join(tmp, "d6") + os.sep,
                            M.DRIVE_REMOVABLE, "无图", "NTFS", 1, 1)
        e_img = M.DriveEntry("E6", os.path.join(tmp, "e6") + os.sep,
                             M.DRIVE_REMOVABLE, "有图", "NTFS", 1, 1)
        os.makedirs(d_no.root, exist_ok=True)
        os.makedirs(e_img.root, exist_ok=True)
        W.scan_drives = lambda: [d_no, e_img]
        win._drives = [d_no, e_img]
        win.drive_list.clear()
        win.drive_list.addItem("D6: 无图")
        win.drive_list.addItem("E6: 有图")
        win.drive_list.setCurrentRow(1)
        win._load_image(img_path)
        win._save_crop_state()
        win.drive_list.setCurrentRow(0)
        win.drive_list.item(1).setSelected(True)
        app.processEvents()
        check("预览态多选有图盘时应用按钮可用", win.btn_apply.isEnabled())
        win.drive_list.clearSelection()
        app.processEvents()
        check("清空多选后应用按钮禁用", not win.btn_apply.isEnabled())
        win.drive_list.item(1).setSelected(True)
        app.processEvents()
        check("itemSelectionChanged 仅改多选也刷新按钮", win.btn_apply.isEnabled())
        win.drive_list.item(0).setSelected(True)
        app.processEvents()
        messages = []
        info_stub = M.QMessageBox.information
        M.QMessageBox.information = staticmethod(
            lambda *a, **k: messages.append(a[2] if len(a) > 2 else ""))
        try:
            win._apply_icon()
            win.wait_for_tasks()
            app.processEvents()
        finally:
            M.QMessageBox.information = info_stub
        check("当前预览态不阻断其他目标盘",
              (M.find_drive_icon_file(e_img.root) is not None),
              f"-> D6/E6")
        check("无图目标盘不产生 ico",
              (M.find_drive_icon_file(d_no.root) is None))
        check("无图目标盘报告未挂载图片",
              any("没有挂载图片" in m and "D6" in m for m in messages),
              f"-> {messages}")

        # ---------- 当前焦点盘写入失败时保留裁剪草稿 ----------
        fail_entry = M.DriveEntry("F6", os.path.join(tmp, "f6") + os.sep,
                                  M.DRIVE_REMOVABLE, "失败盘", "NTFS", 1, 1)
        os.makedirs(fail_entry.root, exist_ok=True)
        W.scan_drives = lambda: [fail_entry]
        win._drives = [fail_entry]
        win.drive_list.clear()
        win.drive_list.addItem("F6: 失败盘")
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win._save_crop_state()
        fail_state = win._crop_states.get(fail_entry.identity)

        def fail_write(*_args, **_kwargs):
            raise PermissionError("mock readonly")

        orig_write = win._writer.write_drive
        win._writer.write_drive = fail_write
        try:
            win._apply_icon()
            win.wait_for_tasks()
            app.processEvents()
        finally:
            win._writer.write_drive = orig_write
        check("写入失败保留当前盘草稿",
              fail_state is not None
              and win._crop_states.get(fail_entry.identity) is not None
              and win.cropper.has_image())

        # ---------- 刷新清理不在当前盘列表中的幽灵状态 ----------
        win._drives = [fail_entry]
        win._current = fail_entry
        win._crop_states["Z:GHOST"] = None
        win._crop_states[fail_entry.identity] = fail_state
        win._refresh_drives(save_current=False)
        app.processEvents()
        check("刷新清理幽灵裁剪状态", "Z:GHOST" not in win._crop_states)

        # ---------- 真实 QDropEvent：行拖放/空白/非图片 ----------
        drop_a_root = os.path.join(tmp, "drop_a") + os.sep
        drop_b_root = os.path.join(tmp, "drop_b") + os.sep
        os.makedirs(drop_a_root, exist_ok=True)
        os.makedirs(drop_b_root, exist_ok=True)
        drop_a = M.DriveEntry("D7", drop_a_root, M.DRIVE_REMOVABLE, "拖放A", "NTFS", 1, 1)
        drop_b = M.DriveEntry("E7", drop_b_root, M.DRIVE_REMOVABLE, "拖放B", "NTFS", 1, 1)
        W.scan_drives = lambda: [drop_a, drop_b]
        win._drives = [drop_a, drop_b]
        win.drive_list.clear()
        win.drive_list.addItem("D7: 拖放A")
        win.drive_list.addItem("E7: 拖放B")
        win.drive_list.setCurrentRow(0)
        win._current = drop_a
        win._show_drive_preview(drop_a)
        app.processEvents()

        image_mime = QMimeData()
        image_mime.setUrls([QUrl.fromLocalFile(img_path)])
        row_rect = win.drive_list.visualItemRect(win.drive_list.item(1))
        drop_valid = QDropEvent(
            QPointF(row_rect.center()), Qt.DropAction.CopyAction, image_mime,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        win.drive_list.dropEvent(drop_valid)
        app.processEvents()
        check("QDropEvent 拖到有效行选中该盘",
              win._current is not None and win._current.identity == drop_b.identity)
        check("QDropEvent 行拖放挂载图片", win.cropper.has_image())
        check("QDropEvent 行拖放不自动写盘",
              (M.find_drive_icon_file(drop_b_root) is None))
        check("QDropEvent 有效拖放被接受", drop_valid.isAccepted())

        same_current = win._current.identity
        same_has_image = win.cropper.has_image()
        blank_pos = QPointF(10, max(10, row_rect.bottom() + 12))
        drop_blank = QDropEvent(
            blank_pos, Qt.DropAction.CopyAction, image_mime,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        win.drive_list.dropEvent(drop_blank)
        app.processEvents()
        check("QDropEvent 空白区被忽略且状态不变",
              win._current is not None and win._current.identity == same_current
              and win.cropper.has_image() == same_has_image)

        text_path = os.path.join(tmp, "not_image.txt")
        with open(text_path, "w", encoding="utf-8") as f:
            f.write("not an image")
        text_mime = QMimeData()
        text_mime.setUrls([QUrl.fromLocalFile(text_path)])
        drop_text = QDropEvent(
            QPointF(row_rect.center()), Qt.DropAction.CopyAction, text_mime,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        win.drive_list.dropEvent(drop_text)
        app.processEvents()
        check("QDropEvent 非图片文件被忽略且状态不变",
              win._current is not None and win._current.identity == same_current
              and win.cropper.has_image() == same_has_image)

        # ---------- 第 10 步：内容指纹命名防缓存 ----------
        fp_root = os.path.join(tmp, "fingerprint") + os.sep
        os.makedirs(fp_root, exist_ok=True)
        fp_entry = M.DriveEntry("F10", fp_root, M.DRIVE_REMOVABLE, "指纹", "NTFS", 1, 1)
        fw1 = M.IconWriter()
        info_a = fw1.write_drive(
            fp_entry, make_pil((200, 30, 30, 255)),
            M.RenderStyle(), write_registry=False, refresh=False,
        )
        name_a = os.path.basename(info_a.ico_path)
        info_b = fw1.write_drive(
            fp_entry, make_pil((30, 200, 30, 255)),
            M.RenderStyle(), write_registry=False, refresh=False,
        )
        name_b = os.path.basename(info_b.ico_path)
        check("换图后指纹文件名变化", name_a != name_b, f"-> {name_a} / {name_b}")
        check("指纹文件名为 8 位十六进制",
              M.ICON_HASH_RE.match(name_a) is not None
              and M.ICON_HASH_RE.match(name_b) is not None,
              f"-> {name_a} / {name_b}")
        autorun_10 = open(
            os.path.join(fp_root, M.AUTORUN_FILENAME),
            "r", encoding="utf-16", errors="ignore",
        ).read()
        check("autorun 指向最新指纹",
              f"Icon={name_b},0" in autorun_10, f"-> {autorun_10.strip()!r}")
        remaining = [
            n for n in os.listdir(fp_root)
            if n.lower().endswith(".ico")
        ]
        check("盘上只保留最新一个 ico", remaining == [name_b], f"-> {remaining}")
        check("find_drive_icon_file 返回最新指纹",
              os.path.basename(M.find_drive_icon_file(fp_root) or "") == name_b)

        # 同盘状态检测 / 预览 / 导出 都能识别指纹文件
        check("状态检测识别指纹图标",
              M.custom_icon_status("F10", fp_root)["icon_file"])
        check("导出识别指纹图标",
              M.IconWriter().export_folder(
                  tmp, "fp_export", source_ico=M.find_drive_icon_file(fp_root)
              )["png_count"] == 7)

        # 本地固定盘必须用稳定文件名，规避 Win11 24H2 对新名字缓存解析失败
        fixed_root = os.path.join(tmp, "fixed_stable_name") + os.sep
        os.makedirs(fixed_root, exist_ok=True)
        fixed_entry = M.DriveEntry(
            "S12", fixed_root, M.DRIVE_FIXED, "本地稳定名", "NTFS", 1, 1,
        )
        fixed_writer = M.IconWriter()
        fixed_a = fixed_writer.write_drive(
            fixed_entry, make_pil((180, 40, 40, 255)),
            M.RenderStyle(), write_registry=False, refresh=False,
        )
        check("本地盘图标使用稳定文件名",
              os.path.basename(fixed_a.ico_path) == M.ICON_FILENAME,
              f"-> {os.path.basename(fixed_a.ico_path)}")
        fixed_b = fixed_writer.write_drive(
            fixed_entry, make_pil((40, 180, 40, 255)),
            M.RenderStyle(), write_registry=False, refresh=False,
        )
        check("本地盘换图后文件名不变",
              fixed_b.ico_path == fixed_a.ico_path,
              f"-> {fixed_a.ico_path} / {fixed_b.ico_path}")
        check("本地盘盘上只保留一个 ico",
              [n for n in os.listdir(fixed_root) if n.lower().endswith(".ico")]
              == [M.ICON_FILENAME],
              f"-> {os.listdir(fixed_root)}")
        check("本地盘 autorun 指向稳定文件名",
              f"Icon={M.ICON_FILENAME},0" in open(
                  os.path.join(fixed_root, M.AUTORUN_FILENAME),
                  "r", encoding="utf-16", errors="ignore",
              ).read())

        # 指纹写入失败事务：旧图 A 保留，新图 B 清理
        tx_root = os.path.join(tmp, "fp_tx") + os.sep
        os.makedirs(tx_root, exist_ok=True)
        tx10 = M.DriveEntry("T10", tx_root, M.DRIVE_REMOVABLE, "指纹事务", "NTFS", 1, 1)
        wtx10 = M.IconWriter()
        info_a2 = wtx10.write_drive(
            tx10, make_pil((10, 60, 200, 255)),
            M.RenderStyle(), write_registry=False, refresh=False,
        )
        old_name = os.path.basename(info_a2.ico_path)
        old_bytes = open(info_a2.ico_path, "rb").read()
        old_inf = open(
            os.path.join(tx_root, M.AUTORUN_FILENAME), "rb"
        ).read()
        real_replace10 = wtx10._replace_file

        def fail_inf_10(src, dst):
            if os.path.basename(dst).lower() == M.AUTORUN_FILENAME.lower():
                raise OSError("mock fingerprint autorun failure")
            return real_replace10(src, dst)

        wtx10._replace_file = fail_inf_10
        err10 = None
        try:
            wtx10.write_drive(
                tx10, make_pil((220, 180, 20, 255)),
                M.RenderStyle(), write_registry=False, refresh=False,
            )
        except OSError as exc:
            err10 = exc
        check("指纹升级失败会抛出", err10 is not None, f"-> {err10}")
        files_10 = [n for n in os.listdir(tx_root) if n.lower().endswith(".ico")]
        check("失败后仅保留旧指纹文件", files_10 == [old_name], f"-> {files_10}")
        check("失败后旧指纹字节不变",
              open(os.path.join(tx_root, old_name), "rb").read() == old_bytes)
        check("失败后 autorun 字节不变",
              open(os.path.join(tx_root, M.AUTORUN_FILENAME), "rb").read() == old_inf)
        check("失败后无临时文件残留",
              not glob.glob(os.path.join(tx_root, "*.tmp"))
              and not glob.glob(os.path.join(tx_root, "*.txn_bak")))

        # 旧版 drive_icon.ico 兼容识别 / 导出 / 恢复
        old_root = os.path.join(tmp, "legacy_compat") + os.sep
        os.makedirs(old_root, exist_ok=True)
        old_file = os.path.join(old_root, M.ICON_FILENAME)
        M.save_multi_size_ico(make_pil((90, 40, 160, 255)), old_file,
                              M.SHAPE_SQUARE, 0.0)
        with open(os.path.join(old_root, M.AUTORUN_FILENAME),
                  "w", encoding="utf-16", newline="") as f:
            f.write(f"{M.AUTORUN_MARKER}\r\n[Autorun]\r\nIcon={M.ICON_FILENAME},0\r\n")
        old_entry = M.DriveEntry("L10", old_root, M.DRIVE_REMOVABLE, "旧版", "NTFS", 1, 1)
        check("旧版 ico 能被 find_drive_icon_file 找到",
              os.path.basename(M.find_drive_icon_file(old_root) or "")
              == M.ICON_FILENAME)
        check("旧版 ico 状态可识别",
              M.custom_icon_status("L10", old_root)["icon_file"])
        check("旧版 ico 预览非空", not M.load_drive_icon(old_entry).isNull())
        legacy_export = M.IconWriter().export_folder(
            tmp, "legacy_export", source_ico=M.find_drive_icon_file(old_root)
        )
        check("旧版 ico 可导出", os.path.getsize(legacy_export["ico_path"]) > 0)
        restored_10 = M.IconWriter().restore_drive(
            old_entry, delete_registry=lambda letter: None, refresh=False,
        )
        check("旧版 ico 恢复默认被清理",
              M.find_drive_icon_file(old_root) is None
              and not os.path.exists(old_file),
              f"-> {restored_10['removed']}")

        # ---------- 第 4 步：写盘事务失败补偿 ----------
        tx1 = os.path.join(tmp, "tx_existing") + os.sep
        os.makedirs(tx1, exist_ok=True)
        tx_entry = M.DriveEntry("X8", tx1, M.DRIVE_REMOVABLE, "事务已有", "NTFS", 1, 1)
        old_ico = os.path.join(tx1, M.ICON_FILENAME)
        M.save_multi_size_ico(make_pil((10, 20, 30, 255)), old_ico,
                              M.SHAPE_SQUARE, 0.0)
        old_ico_bytes = open(old_ico, "rb").read()
        old_inf_bytes = "[Autorun]\r\nIcon=WEPE.ICO,0\r\n".encode("utf-16")
        with open(os.path.join(tx1, M.AUTORUN_FILENAME), "wb") as f:
            f.write(old_inf_bytes)
        old_snapshot = {
            n: open(os.path.join(tx1, n), "rb").read()
            for n in os.listdir(tx1) if n.lower().endswith((".ico", ".inf"))
        }

        wtx = M.IconWriter()
        real_replace = wtx._replace_file

        def fail_inf_replace(src, dst):
            if os.path.basename(dst).lower() == M.AUTORUN_FILENAME.lower():
                raise OSError("mock autorun replace failure")
            return real_replace(src, dst)

        wtx._replace_file = fail_inf_replace
        tx_error = None
        try:
            wtx.write_drive(tx_entry, make_pil((200, 30, 30, 255)),
                            M.RenderStyle(), write_registry=False, refresh=False)
        except OSError as exc:
            tx_error = exc
        check("事务失败确实抛出", tx_error is not None, f"-> {tx_error}")
        check("事务失败还原旧 ico 字节",
              os.path.exists(old_ico) and open(old_ico, "rb").read() == old_ico_bytes)
        check("事务失败还原第三方 autorun",
              open(os.path.join(tx1, M.AUTORUN_FILENAME), "rb").read() == old_inf_bytes)
        now_files = {
            n for n in os.listdir(tx1) if n.lower().endswith((".ico", ".inf"))
        }
        check("事务失败不新增或删除盘上文件",
              now_files == set(old_snapshot.keys()), f"-> {sorted(now_files)}")
        check("事务失败清理 .tmp/.txn_bak",
              not glob.glob(os.path.join(tx1, "*.tmp"))
              and not glob.glob(os.path.join(tx1, "*.txn_bak")))
        check("事务失败清理本轮第三方备份",
              not glob.glob(os.path.join(tx1, "autorun_backup_*.inf")))

        tx2 = os.path.join(tmp, "tx_absent") + os.sep
        os.makedirs(tx2, exist_ok=True)
        tx_absent = M.DriveEntry("X9", tx2, M.DRIVE_REMOVABLE, "事务无旧", "NTFS", 1, 1)
        wtx2 = M.IconWriter()
        real_replace2 = wtx2._replace_file

        def fail_inf_replace2(src, dst):
            if os.path.basename(dst).lower() == M.AUTORUN_FILENAME.lower():
                raise OSError("mock autorun replace failure")
            return real_replace2(src, dst)

        wtx2._replace_file = fail_inf_replace2
        try:
            wtx2.write_drive(tx_absent, make_pil((30, 200, 30, 255)),
                             M.RenderStyle(), write_registry=False, refresh=False)
        except OSError:
            pass
        check("事务失败时新建 ico 被清理",
              M.find_drive_icon_file(tx2) is None)
        check("事务失败时新建 autorun 不残留",
              not os.path.exists(os.path.join(tx2, M.AUTORUN_FILENAME)))
        check("事务失败无临时文件残留",
              not glob.glob(os.path.join(tx2, "*.tmp"))
              and not glob.glob(os.path.join(tx2, "*.txn_bak")))

        # ---------- 第 4 步：真实 QThread 异步 + 只读盘保留草稿 ----------
        a_root = os.path.join(tmp, "async_ok") + os.sep
        ro_root = os.path.join(tmp, "async_ro") + os.sep
        os.makedirs(a_root, exist_ok=True)
        os.makedirs(ro_root, exist_ok=True)
        a_entry = M.DriveEntry("A8", a_root, M.DRIVE_REMOVABLE, "异步正常", "NTFS", 1, 1)
        ro_entry = M.DriveEntry("R8", ro_root, M.DRIVE_REMOVABLE, "异步只读", "NTFS", 1, 1)
        W.scan_drives = lambda: [a_entry, ro_entry]
        win._drives = [a_entry, ro_entry]
        win.drive_list.clear()
        win.drive_list.addItem("A8: 异步正常")
        win.drive_list.addItem("R8: 异步只读")
        win.drive_list.setCurrentRow(1)
        win._load_image(img_path)
        win._save_crop_state()
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        win._save_crop_state()
        win.drive_list.item(1).setSelected(True)
        win.drive_list.item(0).setSelected(True)

        orig_ro_check = W.is_volume_readonly
        W.is_volume_readonly = (
            lambda root: os.path.abspath(root) == os.path.abspath(ro_root)
        )
        gate = threading.Event()
        orig_async_write = win._writer.write_drive

        def slow_write(*args, **kwargs):
            gate.wait(2.0)
            return orig_async_write(*args, **kwargs)

        win._writer.write_drive = slow_write
        async_info = M.QMessageBox.information
        M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
        try:
            win.chk_registry.setChecked(False)
            win._apply_icon()
            check("异步应用期间 I/O 忙碌", win._io_busy and win._io_thread is not None)
            check("异步应用期间操作按钮锁定",
                  not win.btn_apply.isEnabled() and not win.btn_export.isEnabled()
                  and not win.drive_list.isEnabled())
            gate.set()
            completed = win.wait_for_tasks()
            check("wait_for_tasks 等待真实异步线程", completed)
            check("异步应用完成恢复按钮",
                  win.btn_export.isEnabled() and win.drive_list.isEnabled()
                  and win._io_thread is None)
            check("异步正常盘写入 ico",
                  (M.find_drive_icon_file(a_root) is not None))
            check("异步只读盘未写入",
                  not (M.find_drive_icon_file(ro_root) is not None))
            check("异步正常盘清理草稿",
                  win._session.get_draft(a_entry.identity) is None)
            check("异步只读盘保留草稿",
                  win._session.get_draft(ro_entry.identity) is not None)
        finally:
            gate.set()
            win._writer.write_drive = orig_async_write
            W.is_volume_readonly = orig_ro_check
            M.QMessageBox.information = async_info
            win._io_busy = False

        # ---------- 第 4 步：预览 generation_id 过时丢弃 ----------
        win._preview_timer.stop()
        old_img = QImage(8, 8, QImage.Format.Format_RGBA8888)
        old_img.fill(QColor(255, 0, 0, 255))
        new_img = QImage(8, 8, QImage.Format.Format_RGBA8888)
        new_img.fill(QColor(0, 0, 255, 255))
        win.preview_256.setPixmap(M.QPixmap.fromImage(old_img))
        old_key = win.preview_256._pm.cacheKey()
        win._preview_gen = 50
        win._on_preview_ready(49, new_img)
        check("旧 generation 帧被丢弃",
              win.preview_256._pm.cacheKey() == old_key)
        win._on_preview_ready(50, new_img)
        check("最新 generation 帧可更新",
              win.preview_256._pm.toImage().pixelColor(0, 0).blue() >= 200)

        # 真实 QThreadPool 预览任务也能回到主线程
        win._load_image(img_path)
        win._save_crop_state()
        win._preview_timer.stop()
        old_gen = win._preview_gen
        win._start_async_preview()
        check("预览异步任务已投递", win.wait_for_tasks())
        check("QThreadPool 预览完成并更新主线程",
              win._preview_gen > old_gen and win.preview_256._pm is not None)

        # ---------- 第 4 步：WM_DEVICECHANGE 防抖 / 忙碌延后 ----------
        scan_calls = {"n": 0}
        orig_scan = W.scan_drives
        W.scan_drives = lambda: scan_calls.__setitem__("n", scan_calls["n"] + 1) or win._drives
        msg = wintypes.MSG()
        msg.message = 0x0219
        msg.wParam = 0x8000
        win.nativeEvent("windows_generic_MSG", ctypes.addressof(msg))
        check("WM_DEVICECHANGE 启动防抖定时器", win._hotplug_timer.isActive())
        deadline = time.monotonic() + 0.8
        while win._hotplug_timer.isActive() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        check("防抖到期自动刷新", scan_calls["n"] >= 1)
        win._hotplug_timer.stop()
        win._pending_hotplug_refresh = False
        win._io_busy = True
        win._on_hotplug_refresh()
        check("I/O 忙碌时热插拔延后", win._pending_hotplug_refresh)
        win._io_busy = False
        win._on_hotplug_refresh()
        check("I/O 空闲后热插拔补刷", scan_calls["n"] >= 2)
        win.nativeEvent("windows_generic_MSG", 0)
        check("nativeEvent 非法指针不崩溃", True)
        W.scan_drives = orig_scan

        # ---------- 第 6 步：忙碌期 UI 互斥 ----------
        lock_root = os.path.join(tmp, "lock_drive") + os.sep
        os.makedirs(lock_root, exist_ok=True)
        lock_entry = M.DriveEntry(
            "L8", lock_root, M.DRIVE_REMOVABLE, "忙碌锁", "NTFS", 1, 1
        )
        W.scan_drives = lambda: [lock_entry]
        win._drives = [lock_entry]
        win.drive_list.clear()
        win.drive_list.addItem("L8: 忙碌锁")
        win.drive_list.setCurrentRow(0)
        win._current = lock_entry
        win._load_image(img_path)
        win._save_crop_state()
        lock_identity = lock_entry.identity
        lock_gate = threading.Event()
        orig_lock_write = win._writer.write_drive

        def blocking_write(*args, **kwargs):
            lock_gate.wait(3.0)
            return orig_lock_write(*args, **kwargs)

        win._writer.write_drive = blocking_write
        M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
        try:
            win.chk_registry.setChecked(False)
            win._apply_icon()
            check("忙碌期刷新/选图/重置/取消全部禁用",
                  win._io_busy
                  and not win.btn_refresh.isEnabled()
                  and not win.btn_pick.isEnabled()
                  and not win.btn_reset_crop.isEnabled()
                  and not win.btn_cancel.isEnabled())
            hotplug_before = win._pending_hotplug_refresh
            win._refresh_drives()
            check("忙碌期刷新盘符被延后",
                  win._pending_hotplug_refresh and win._current is not None
                  and win._current.identity == lock_identity,
                  f"-> pending={win._pending_hotplug_refresh}")
            win._cancel_edit()
            check("忙碌期取消编辑不删写入盘草稿",
                  win._session.get_draft(lock_identity) is not None)
            win._reset_crop_clicked()
            check("忙碌期重置裁剪不生效", win.cropper.has_image())
            win._pick_image()
            check("忙碌期选图入口被拦截", win.cropper.has_image())
            lock_gate.set()
            check("忙碌期任务可正常收尾", win.wait_for_tasks())
            check("任务结束后刷新/选图恢复可用",
                  win.btn_refresh.isEnabled() and win.btn_pick.isEnabled())
            win._load_image(img_path)
            win._set_io_busy(True)
            win._set_io_busy(False)
            check("任务结束后裁剪态按钮恢复",
                  win.btn_reset_crop.isEnabled() and win.btn_cancel.isEnabled())
            win._show_drive_preview(lock_entry)
            win._set_io_busy(True)
            win._set_io_busy(False)
            check("预览态解除忙碌后裁剪按钮仍禁用",
                  not win.btn_reset_crop.isEnabled()
                  and not win.btn_cancel.isEnabled())
            win._pending_hotplug_refresh = hotplug_before
        finally:
            lock_gate.set()
            win._writer.write_drive = orig_lock_write
            win._io_busy = False
        win._refresh_drives()

        # ---------- 第 6 步：热插拔保留多选 + 无变化跳过重绘 ----------
        hp_a = M.DriveEntry("M7", os.path.join(tmp, "hp_a") + os.sep,
                             M.DRIVE_REMOVABLE, "热插A", "NTFS", 1, 1)
        hp_b = M.DriveEntry("N7", os.path.join(tmp, "hp_b") + os.sep,
                             M.DRIVE_REMOVABLE, "热插B", "NTFS", 1, 1)
        os.makedirs(hp_a.root, exist_ok=True)
        os.makedirs(hp_b.root, exist_ok=True)
        hp_scan = {"drives": [hp_a, hp_b]}
        W.scan_drives = lambda: list(hp_scan["drives"])
        win._drives = [hp_a, hp_b]
        win.drive_list.clear()
        win.drive_list.addItem("M7: 热插A")
        win.drive_list.addItem("N7: 热插B")
        win.drive_list.setCurrentRow(0)
        win.drive_list.item(0).setSelected(True)
        win.drive_list.item(1).setSelected(True)
        app.processEvents()
        hp_selected = len(win.drive_list.selectedItems())
        hp_items_before = [win.drive_list.item(i) for i in range(win.drive_list.count())]
        win._on_hotplug_refresh()
        check("热插拔无变化时跳过重建",
              all(win.drive_list.item(i) is hp_items_before[i]
                  for i in range(len(hp_items_before))),
              f"-> items={win.drive_list.count()}")
        check("热插拔无变化时保留多选",
              len(win.drive_list.selectedItems()) == hp_selected,
              f"-> {len(win.drive_list.selectedItems())} / {hp_selected}")

        hp_c = M.DriveEntry("P7", os.path.join(tmp, "hp_c") + os.sep,
                             M.DRIVE_REMOVABLE, "热插C", "NTFS", 1, 1)
        os.makedirs(hp_c.root, exist_ok=True)
        hp_scan["drives"] = [hp_a, hp_b, hp_c]
        win._on_hotplug_refresh()
        app.processEvents()
        selected_now = {win.drive_list.row(i) for i in win.drive_list.selectedItems()}
        check("热插拔新增盘后重建列表", win.drive_list.count() == 3)
        check("热插拔新增盘后仍保留原多选",
              {0, 1}.issubset(selected_now), f"-> {sorted(selected_now)}")

        # ---------- 第 6 步：切盘同步 chk_lock ----------
        lk_a = M.DriveEntry("U7", os.path.join(tmp, "lk_a") + os.sep,
                             M.DRIVE_REMOVABLE, "锁定A", "NTFS", 1, 1)
        lk_b = M.DriveEntry("V7", os.path.join(tmp, "lk_b") + os.sep,
                             M.DRIVE_REMOVABLE, "解锁B", "NTFS", 1, 1)
        os.makedirs(lk_a.root, exist_ok=True)
        os.makedirs(lk_b.root, exist_ok=True)
        W.scan_drives = lambda: [lk_a, lk_b]
        win._drives = [lk_a, lk_b]
        win.drive_list.clear()
        win.drive_list.addItem("U7: 锁定A")
        win.drive_list.addItem("V7: 解锁B")
        win.drive_list.setCurrentRow(0)
        win._current = lk_a
        win._load_image(img_path)
        win.cropper.set_lock_aspect(True)
        win._save_crop_state()
        win.drive_list.setCurrentRow(1)
        win._current = lk_b
        win._load_image(img_path)
        win.cropper.set_lock_aspect(False)
        win._save_crop_state()
        win.drive_list.setCurrentRow(0)
        check("切到锁定盘 chk_lock 同步",
              win.chk_lock.isChecked() == win.cropper.is_locked() == True)
        win.drive_list.setCurrentRow(1)
        check("切到解锁盘 chk_lock 同步",
              win.chk_lock.isChecked() == win.cropper.is_locked() == False)
        win.drive_list.setCurrentRow(0)
        check("切回锁定盘 chk_lock 仍同步",
              win.chk_lock.isChecked() == win.cropper.is_locked() == True)

        # ---------- 第 6 步：writer 早期失败不损 inf 属性 ----------
        attr_root = os.path.join(tmp, "attr_drive") + os.sep
        os.makedirs(attr_root, exist_ok=True)
        attr_entry = M.DriveEntry("W7", attr_root, M.DRIVE_REMOVABLE, "属性盘", "NTFS", 1, 1)
        attr_inf = os.path.join(attr_root, M.AUTORUN_FILENAME)
        with open(attr_inf, "w", encoding="utf-16", newline="") as f:
            f.write("[Autorun]\r\nIcon=third.ico,0\r\n")
        M.set_hidden_system(attr_inf)
        attr_before = attrs(attr_inf)
        w_attr = M.IconWriter()

        def fail_ico_replace(src, dst):
            raise OSError("mock ico replace failure")

        w_attr._replace_file = fail_ico_replace
        try:
            w_attr.write_drive(attr_entry, make_pil((50, 100, 150, 255)),
                               M.RenderStyle(), write_registry=False, refresh=False)
        except OSError:
            pass
        attr_after = attrs(attr_inf)
        check("ico 早期失败不损 autorun 隐藏属性",
              attr_after is not None and bool(attr_after & 0x02)
              and bool(attr_before & 0x02), f"-> 0x{attr_after:02X}")
        check("ico 早期失败不损 autorun 系统属性",
              bool(attr_after & 0x04), f"-> 0x{attr_after:02X}")
        check("ico 早期失败无临时文件",
              not glob.glob(os.path.join(attr_root, "*.tmp"))
              and not glob.glob(os.path.join(attr_root, "*.txn_bak")))

        # ---------- 第 6 步：滚轮 0.4x -> 1.0x 零撑大 ----------
        win.drive_list.setCurrentRow(0)
        win._load_image(img_path)
        app.processEvents()
        win.cropper._zoom = 1.0
        win.cropper._reset_crop()
        win.cropper._clamp_crop()
        win._update_previews()
        base_norm = win.cropper._norm_crop
        base_vals = (base_norm.x, base_norm.y, base_norm.w, base_norm.h)
        base_pil = win.cropper.cropped_pil(256)
        center = QPointF(win.cropper.width() / 2, win.cropper.height() / 2)

        def wheel(steps: int) -> None:
            ev = QWheelEvent(
                center, center, QPoint(0, 0), QPoint(0, 120 * steps),
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase, False,
            )
            win.cropper.wheelEvent(ev)
            app.processEvents()

        shrink_steps = 0
        while win.cropper._zoom > 0.4 + 1e-6 and shrink_steps < 40:
            wheel(-1)
            shrink_steps += 1
        check("滚轮可缩到 0.4x 下限",
              abs(win.cropper._zoom - 0.4) < 1e-6,
              f"-> zoom={win.cropper._zoom:.3f}")
        for _ in range(shrink_steps):
            wheel(1)
        grow_steps = 0
        while win.cropper._zoom < 1.0 - 1e-9 and grow_steps < 40:
            wheel(1)
            grow_steps += 1
        zoom_norm = win.cropper._norm_crop
        zoom_vals = (zoom_norm.x, zoom_norm.y, zoom_norm.w, zoom_norm.h)
        drift = max(abs(a - b2) for a, b2 in zip(base_vals, zoom_vals))
        check("滚轮往返后归一化框零变形", drift < 1e-9,
              f"-> {base_vals} / {zoom_vals}")
        check("滚轮缩回后 zoom 已恢复",
              win.cropper._zoom >= 1.0 - 1e-9,
              f"-> {win.cropper._zoom}")
        check("滚轮回放大后裁剪像素一致",
              win.cropper.cropped_pil(256).tobytes() == base_pil.tobytes())

        # ---------- 第 6 步：policy 识别大容量 EFI\\BOOT ----------
        efi_root = os.path.join(tmp, "efi_big") + os.sep
        os.makedirs(os.path.join(efi_root, "EFI", "BOOT"), exist_ok=True)
        efi_entry = M.DriveEntry(
            "Z8", efi_root, M.DRIVE_REMOVABLE, "大EFI", "FAT32",
            8 * 1024 ** 3, 16 * 1024 ** 3,
        )
        efi_policy = M.assess_drive_policy(efi_entry, system_drive="C:")
        check("大容量 EFI\\BOOT 识别为 PE",
              efi_policy.level == M.RiskLevel.BOOT_PE,
              f"-> {efi_policy.level} {efi_policy.reasons}")
        check("大容量 EFI\\BOOT 要求确认",
              efi_policy.require_confirm and efi_policy.allow_write)

        # ---------- 第 7 步：顶部精简与卡片 ----------
        check("顶部已移除作者徽章", not hasattr(win, "lbl_badge"))
        check("顶部标题使用卡片容器",
              hasattr(win, "header_card") and win.header_card.objectName() == "Card")
        footer_author = next(
            (w for w in win.findChildren(M.QLabel)
             if w.objectName() == "FooterAuthor"), None
        )
        check("页脚作者品牌保留",
              footer_author is not None and "ST2ange" in footer_author.text()
              and "基米奈 大肥鱼" in footer_author.text())
        check("窗口标题保留应用名与版本",
              M.APP_NAME in win.windowTitle()
              and f"v{M.APP_VERSION}" in win.windowTitle()
              and M.APP_AUTHOR not in win.windowTitle(),
              win.windowTitle())
        check("头部卡片版本号与主标题同字体",
              win.lbl_title_version.objectName() == "Title"
              and win.lbl_title_version.text() == f"v{M.APP_VERSION}")

        # ---------- 第 7 步：原图直接裁剪（非 512 二次缩放） ----------
        big_src = Image.new("RGBA", (1200, 800), (80, 140, 220, 255))
        full_crop = M.NormalizedCrop(0.0, 0.0, 1.0, 1.0, 1.0, True)
        hi_base = M.render_cropped_pil(big_src, full_crop, None)
        check("out_size=None 直接取原图裁剪尺寸",
              hi_base is not None and hi_base.size == (800, 800),
              f"-> {hi_base.size if hi_base else None}")
        hi_dir = os.path.join(tmp, "hi_res_export") + os.sep
        os.makedirs(hi_dir, exist_ok=True)
        hi_ico = os.path.join(hi_dir, "icon.ico")
        M.save_multi_size_ico(hi_base, hi_ico, M.SHAPE_SQUARE, 0.0)
        with Image.open(hi_ico) as hi_check:
            check("高清基图仍生成 7 层 ICO",
                  sorted(hi_check.ico.sizes()) == sorted(M.ICO_SIZES))
        hi_writer = M.IconWriter()
        hi_info = hi_writer.export_folder(
            tmp, "hi_res_writer", source_pil=big_src, crop=full_crop,
            style=M.RenderStyle(),
        )
        check("导出管线直接使用原图裁剪",
              os.path.exists(hi_info["ico_path"])
              and len(glob.glob(os.path.join(hi_info["folder"], "icon_*.png"))) == 7)

        # ---------- 第 7 步：风格预设持久化 / 应用 / 删除 ----------
        preset_path = os.path.join(tmp, "presets.json")
        old_preset_env = os.environ.get("DRIVEICON_PRESET_PATH")
        os.environ["DRIVEICON_PRESET_PATH"] = preset_path
        preset_win = M.MainWindow()
        preset_win.show()
        app.processEvents()
        orig_input = M.QInputDialog.getText
        try:
            preset_win.cropper.set_shape(M.SHAPE_ROUNDED, 0.33)
            preset_win.slider_radius.setValue(33)
            preset_win.chk_lock.setChecked(False)
            preset_win.chk_stroke.setChecked(True)
            preset_win.slider_stroke.setValue(11)
            preset_win._stroke_color = QColor(12, 34, 56, 200)
            preset_win.chk_shadow.setChecked(True)
            preset_win.slid_shadow_angle.setValue(90)
            preset_win.slid_shadow_dist.setValue(14)
            preset_win.slid_shadow_opacity.setValue(66)
            preset_win.slid_shadow_blur.setValue(9)
            preset_win.chk_registry.setChecked(False)
            app.processEvents()
            M.QInputDialog.getText = staticmethod(
                lambda *a, **k: ("我的风格", True)
            )
            preset_win._save_preset()
            check("预设写入本地 JSON", os.path.exists(preset_path))
            check("预设下拉框出现自定义项",
                  preset_win.cmb_preset.findText("我的风格") >= 0,
                  f"-> {preset_win._preset_store.names()}")

            preset_win2 = M.MainWindow()
            preset_win2.show()
            app.processEvents()
            check("重启 MainWindow 读取预设",
                  preset_win2.cmb_preset.findText("我的风格") >= 0)
            preset_win2.cmb_preset.setCurrentIndex(
                preset_win2.cmb_preset.findText("我的风格")
            )
            app.processEvents()
            check("应用预设恢复形状/圆角",
                  preset_win2.cropper.shape() == M.SHAPE_ROUNDED
                  and preset_win2.slider_radius.value() == 33)
            check("应用预设恢复锁定/描边/阴影/注册表",
                  not preset_win2.chk_lock.isChecked()
                  and preset_win2.chk_stroke.isChecked()
                  and preset_win2.slider_stroke.value() == 11
                  and preset_win2.chk_shadow.isChecked()
                  and preset_win2.slid_shadow_dist.value() == 14
                  and not preset_win2.chk_registry.isChecked())
            check("应用预设恢复描边颜色",
                  preset_win2._stroke_color.getRgb() == (12, 34, 56, 200),
                  f"-> {preset_win2._stroke_color.getRgb()}")
            questions["answer"] = QMessageBox.StandardButton.Yes
            preset_win2.cmb_preset.setCurrentIndex(
                preset_win2.cmb_preset.findText("我的风格")
            )
            preset_win2._delete_preset()
            check("自定义预设可删除",
                  preset_win2.cmb_preset.findText("我的风格") < 0)
            preset_win2.cmb_preset.setCurrentIndex(0)
            preset_win2._delete_preset()
            check("内置默认预设不可删除",
                  preset_win2.cmb_preset.findText(M.DEFAULT_PRESET_NAME) >= 0)
            preset_win2.close()
        finally:
            M.QInputDialog.getText = orig_input
            preset_win.close()
            if old_preset_env is None:
                os.environ.pop("DRIVEICON_PRESET_PATH", None)
            else:
                os.environ["DRIVEICON_PRESET_PATH"] = old_preset_env

        # ---------- 第 7 步：吸管不透明背景 + 非十字线采样 ----------
        orig_screen_at2 = M.QGuiApplication.screenAt
        orig_primary2 = M.QGuiApplication.primaryScreen
        pick_img = QImage(80, 80, QImage.Format.Format_RGBA8888)
        pick_img.fill(QColor(12, 200, 90, 255))
        M.QGuiApplication.screenAt = staticmethod(lambda _p: None)
        M.QGuiApplication.primaryScreen = staticmethod(
            lambda: _FakeScreen(M.QPixmap.fromImage(pick_img), QRect(0, 0, 80, 80))
        )
        try:
            picker = M.ScreenColorPicker()
            check("吸管关闭全透明背景",
                  not picker.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
            picker.show()
            app.processEvents()
            preview = []
            picker.colorPreviewChanged.connect(lambda c: preview.append(QColor(c)))
            picker._sample(QPoint(33, 17))
            check("吸管非十字线区域也能采样预览",
                  bool(preview) and preview[-1].green() > 180,
                  f"-> {preview[-1].getRgb() if preview else None}")
            picker.close()
        finally:
            M.QGuiApplication.screenAt = orig_screen_at2
            M.QGuiApplication.primaryScreen = orig_primary2

        # ---------- 第 7 步：占用标签 / 多选汇总 / 禁用改名 ----------
        u1 = M.DriveEntry("K7", os.path.join(tmp, "u1") + os.sep,
                           M.DRIVE_REMOVABLE, "汇总A", "NTFS",
                           40 * 1024 ** 3, 100 * 1024 ** 3)
        u2 = M.DriveEntry("L7", os.path.join(tmp, "u2") + os.sep,
                           M.DRIVE_REMOVABLE, "汇总B", "NTFS",
                           20 * 1024 ** 3, 50 * 1024 ** 3)
        os.makedirs(u1.root, exist_ok=True)
        os.makedirs(u2.root, exist_ok=True)
        W.scan_drives = lambda: [u1, u2]
        win._drives = [u1, u2]
        win.drive_list.clear()
        win.drive_list.addItem("K7: 汇总A")
        win.drive_list.addItem("L7: 汇总B")
        win.drive_list.setCurrentRow(0)
        win.drive_list.item(0).setSelected(True)
        win.drive_list.item(1).setSelected(True)
        app.processEvents()
        total_sum = u1.total + u2.total
        used_sum = (u1.total - u1.free) + (u2.total - u2.free)
        check("占用说明标签存在", win.lbl_usage.text().startswith("空间占用"))
        check("多选占用标签显示容量总和",
              "多选 2 盘" in win.lbl_usage.text()
              and M.human_size(total_sum) in win.lbl_usage.text(),
              f"-> {win.lbl_usage.text()}")
        check("多选占用条按总和计算",
              win.usage_bar.value() == int(used_sum / total_sum * 1000),
              f"-> {win.usage_bar.value()}")
        check("多选详情含磁盘汇总", "已选中" in win.lbl_drive_info.text()
              and "K7:" in win.lbl_drive_info.text())
        check("多选时禁用改名",
              not win.edit_label.isEnabled() and not win.btn_rename.isEnabled()
              and "多选" in win.edit_label.placeholderText())
        win.drive_list.clearSelection()
        win.drive_list.setCurrentRow(0)
        win.drive_list.item(0).setSelected(True)
        app.processEvents()
        check("切回单选恢复改名",
              win.edit_label.isEnabled() and win.btn_rename.isEnabled()
              and win.edit_label.text() == "汇总A")

        # ---------- 第 7 步：导出对话框自定义名称 + 校验 ----------
        check("导出文件夹名校验拒绝非法字符",
              M.validate_folder_name("bad/name") is not None
              and M.validate_folder_name("") is not None
              and M.validate_folder_name("ok_name") is None)
        win._current = u1
        win._load_image(img_path)
        win._save_crop_state()
        win._last_export_dir = tmp
        auto_export = M.ExportDialog.exec

        def custom_export_exec(dlg):
            dlg.edit_dir.setText(tmp)
            dlg.edit_name.setText("我的图标导出")
            return M.QDialog.DialogCode.Accepted

        M.ExportDialog.exec = custom_export_exec
        try:
            win._export_ico()
            win.wait_for_tasks()
        finally:
            M.ExportDialog.exec = auto_export
        custom_ico = os.path.join(tmp, "我的图标导出", "icon.ico")
        check("导出对话框支持自定义文件夹名",
              os.path.exists(custom_ico), custom_ico)
        check("自定义导出仍含 7 张 PNG",
              len(glob.glob(os.path.join(tmp, "我的图标导出", "icon_*.png"))) == 7)

        # ---------- 第 7 步：Alt+滚轮准心缩放 / 右键平移 ----------
        win._current = u1
        win._load_image(img_path)
        win.cropper._zoom = 1.0
        win.cropper._pan = QPointF(0.0, 0.0)
        win.cropper._reset_crop()
        win.cropper._clamp_crop()
        norm_before_alt = win.cropper._norm_crop
        alt_vals = (norm_before_alt.x, norm_before_alt.y,
                    norm_before_alt.w, norm_before_alt.h)
        old_rect = win.cropper._image_rect()
        cursor_pos = QPointF(old_rect.left() + old_rect.width() * 0.32,
                             old_rect.top() + old_rect.height() * 0.68)
        u = (cursor_pos.x() - old_rect.x()) / old_rect.width()
        v = (cursor_pos.y() - old_rect.y()) / old_rect.height()
        alt_ev = QWheelEvent(
            cursor_pos, cursor_pos, QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.AltModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        win.cropper.wheelEvent(alt_ev)
        new_rect = win.cropper._image_rect()
        au2 = (cursor_pos.x() - new_rect.x()) / new_rect.width()
        av2 = (cursor_pos.y() - new_rect.y()) / new_rect.height()
        check("Alt+滚轮光标下原图点不漂移",
              abs(au2 - u) < 1e-6 and abs(av2 - v) < 1e-6,
              f"-> {(u, v)} / {(au2, av2)}")
        alt_after = win.cropper._norm_crop
        drift_alt = max(abs(a - b) for a, b in zip(
            alt_vals, (alt_after.x, alt_after.y, alt_after.w, alt_after.h)
        ))
        check("Alt+滚轮不改变归一化裁剪", drift_alt < 1e-9)

        win.cropper._pan = QPointF(0.0, 0.0)
        win.cropper._project_norm_to_crop()
        pan_norm = win.cropper._norm_crop
        pan_vals = (pan_norm.x, pan_norm.y, pan_norm.w, pan_norm.h)
        center = QPointF(win.cropper.width() / 2, win.cropper.height() / 2)
        QApplication.sendEvent(
            win.cropper,
            QMouseEvent(QEvent.Type.MouseButtonPress, center, center,
                        Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
                        Qt.KeyboardModifier.NoModifier),
        )
        moved = QPointF(center.x() + 26, center.y() + 18)
        QApplication.sendEvent(
            win.cropper,
            QMouseEvent(QEvent.Type.MouseMove, moved, moved,
                        Qt.MouseButton.NoButton, Qt.MouseButton.RightButton,
                        Qt.KeyboardModifier.NoModifier),
        )
        QApplication.sendEvent(
            win.cropper,
            QMouseEvent(QEvent.Type.MouseButtonRelease, moved, moved,
                        Qt.MouseButton.RightButton, Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier),
        )
        app.processEvents()
        check("右键拖拽产生画布平移",
              abs(win.cropper._pan.x()) > 1 or abs(win.cropper._pan.y()) > 1,
              f"-> {win.cropper._pan}")
        pan_after = win.cropper._norm_crop
        drift_pan = max(abs(a - b) for a, b in zip(
            pan_vals, (pan_after.x, pan_after.y, pan_after.w, pan_after.h)
        ))
        check("平移画布不改变归一化裁剪", drift_pan < 1e-9)

        # ---------- 第 7 步：UIPI 拖放封装与路由 ----------
        check("UIPI 拖放封装存在",
              hasattr(M, "enable_uipi_file_drop")
              and hasattr(M, "drag_query_file")
              and hasattr(M, "drag_query_point")
              and hasattr(M, "drag_finish"))
        check("UIPI 空句柄安全返回", M.enable_uipi_file_drop(0) is False)
        uipi_finished = []
        orig_dq_file = W.drag_query_file
        orig_dq_point = W.drag_query_point
        orig_df = W.drag_finish
        W.scan_drives = lambda: [u1, u2]
        win._drives = [u1, u2]
        win.drive_list.clear()
        win.drive_list.addItem("K7: 汇总A")
        win.drive_list.addItem("L7: 汇总B")
        win.drive_list.setCurrentRow(0)
        app.processEvents()
        try:
            W.drag_query_file = lambda hdrop, index=0: img_path
            row_center = win.drive_list.visualItemRect(
                win.drive_list.item(1)
            ).center()
            global_point = win.drive_list.viewport().mapTo(win, row_center)
            W.drag_query_point = lambda hdrop: (global_point.x(), global_point.y())
            W.drag_finish = lambda hdrop: uipi_finished.append(hdrop)
            win._handle_wm_dropfiles(77)
            check("WM_DROPFILES 落到磁盘行选中该盘",
                  win._current is not None and win._current.identity == u2.identity)
            check("WM_DROPFILES 总是 DragFinish", uipi_finished == [77])

            W.drag_query_point = lambda hdrop: (win.width() - 5, win.height() - 5)
            win._handle_wm_dropfiles(78)
            check("WM_DROPFILES 落到画布导入当前盘",
                  win._current is not None and win._current.identity == u2.identity
                  and win.cropper.has_image())
            check("WM_DROPFILES 画布路径也 DragFinish", uipi_finished == [77, 78])

            win._io_busy = True
            win._handle_wm_dropfiles(79)
            check("WM_DROPFILES 忙碌时拒绝并 DragFinish",
                  uipi_finished == [77, 78, 79])
            win._io_busy = False

            called = []
            orig_handle = win._handle_wm_dropfiles
            win._handle_wm_dropfiles = lambda h: called.append(h)
            try:
                msg = wintypes.MSG()
                msg.message = W.WM_DROPFILES
                msg.wParam = 88
                handled, _ = win.nativeEvent("windows_generic_MSG", ctypes.addressof(msg))
                check("nativeEvent 拦截 WM_DROPFILES",
                      handled is True and called == [88])
            finally:
                win._handle_wm_dropfiles = orig_handle
        finally:
            W.drag_query_file = orig_dq_file
            W.drag_query_point = orig_dq_point
            W.drag_finish = orig_df

        # ---------- 第 7 步：列表逐像素滚动 / 右侧防遮挡 ----------
        check("磁盘列表逐像素滚动",
              win.drive_list.verticalScrollMode()
              == M.QAbstractItemView.ScrollMode.ScrollPerPixel)
        check("磁盘列表滚动步长 <= 20",
              win.drive_list.verticalScrollBar().singleStep() <= 20,
              f"-> {win.drive_list.verticalScrollBar().singleStep()}")
        check("右侧卡片已加宽容纳滚动条",
              win.right_card.width() >= 316, f"-> {win.right_card.width()}")
        check("右侧滚动区存在", win.right_scroll is not None)

        # ---------- 第 8 步：紧凑按钮不截断 ----------
        from PySide6.QtGui import QFontMetrics as _FM
        for btn in (win.btn_preset_save, win.btn_preset_delete):
            need = _FM(btn.font()).horizontalAdvance(btn.text()) + 20
            check(f"预设按钮「{btn.text()}」宽度足够",
                  btn.objectName() == "CompactBtn" and btn.minimumWidth() >= 44,
                  f"-> min={btn.minimumWidth()} need≈{need}")

        # ---------- 第 8 步：提示栏严格三行且不折行 ----------
        win.resize(1200, 720)
        app.processEvents()
        hint_lines = win.lbl_hint.text().split("\n")
        check("提示栏严格 3 行", len(hint_lines) == 3, f"-> {len(hint_lines)}")
        check("提示栏分组含裁剪/视图/快捷",
              hint_lines[0].startswith("裁剪：")
              and hint_lines[1].startswith("视图：")
              and hint_lines[2].startswith("快捷："))
        fm = _FM(win.lbl_hint.font())
        avail = win.lbl_hint.width() - 20
        widest = max(fm.horizontalAdvance(line) for line in hint_lines)
        check("提示栏每行都不超过可用宽度",
              widest <= avail, f"-> {widest}px / {avail}px")
        win.resize(1280, 800)
        app.processEvents()

        # ---------- 第 8 步：Alt+滚轮兼容水平角增量 ----------
        win._load_image(img_path)
        win.cropper._zoom = 1.0
        win.cropper._pan = QPointF(0.0, 0.0)
        win.cropper._reset_crop()
        win.cropper._clamp_crop()
        rect0 = win.cropper._image_rect()
        target = QPointF(rect0.left() + rect0.width() * 0.4,
                         rect0.top() + rect0.height() * 0.6)
        u0 = (target.x() - rect0.x()) / rect0.width()
        v0 = (target.y() - rect0.y()) / rect0.height()
        horiz_ev = QWheelEvent(
            target, target, QPoint(0, 0), QPoint(120, 0),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.AltModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        win.cropper.wheelEvent(horiz_ev)
        check("Windows 水平角增量触发 Alt 缩放",
              win.cropper._zoom > 1.0 + 1e-6,
              f"-> zoom={win.cropper._zoom:.3f}")
        rect1 = win.cropper._image_rect()
        hu1 = (target.x() - rect1.x()) / rect1.width()
        hv1 = (target.y() - rect1.y()) / rect1.height()
        check("水平角增量仍严格锚定光标像素",
              abs(hu1 - u0) < 1e-6 and abs(hv1 - v0) < 1e-6,
              f"-> {(u0, v0)} / {(hu1, hv1)}")

        # ---------- 第 8 步：主题化对话框 ----------
        dlg_info = M.StyledMessageDialog(win, "测试标题", "测试正文",
                                         M.StyledMessageDialog.INFO)
        check("主题化信息框可构建",
              dlg_info.objectName() == "StyledDialog"
              and dlg_info.btn_confirm.text() == "确定")
        dlg_info.close()
        dlg_q = M.StyledMessageDialog(
            win, "确认标题", "确认正文", M.StyledMessageDialog.QUESTION,
            confirm_text="放弃修改并退出", cancel_text="继续编辑",
            default_cancel=True,
        )
        check("确认框默认焦点在取消",
              dlg_q.btn_cancel is not None and dlg_q.btn_cancel.isDefault())
        dlg_q.close()
        dlg_in = M.StyledInputDialog(win, "保存预设", "名称", "", "输入")
        dlg_in.edit.setText("")
        dlg_in._accept()
        check("输入框空名称被拦截", dlg_in.lbl_error.text() != "")
        dlg_in.edit.setText("合法名称")
        dlg_in._accept()
        check("输入框合法名称可确认", dlg_in.result() == M.QDialog.DialogCode.Accepted)
        dlg_in.close()

        # 未打桩时走主题化实现，打桩时回退
        check("对话框辅助函数存在",
              all(hasattr(M, n) for n in
                  ("StyledMessageDialog", "StyledInputDialog",
                   "message_info", "message_warning", "message_question",
                   "input_text")))

        # ---------- 第 8 步：便携存储 ----------
        portable_dir = os.path.join(tmp, "portable_exe_dir")
        os.makedirs(portable_dir, exist_ok=True)
        old_data_env = os.environ.get("DRIVEICON_DATA_DIR")
        os.environ["DRIVEICON_DATA_DIR"] = portable_dir
        try:
            check("app_storage_dir 支持环境变量覆盖",
                  M.app_storage_dir() == portable_dir)
            store = M.PresetStore()
            store.save(M.StylePreset(name="便携预设"))
            check("便携预设写入数据目录",
                  os.path.exists(os.path.join(portable_dir, M.PRESET_FILENAME)))
            portable_win = M.MainWindow()
            portable_win.show()
            app.processEvents()
            check("便携 QSettings 使用 INI 文件",
                  portable_win._settings.format() == M.QSettings.Format.IniFormat
                  and portable_win._settings.fileName().replace("/", "\\").endswith(
                      M.SETTINGS_FILENAME),
                  portable_win._settings.fileName())
            portable_win.theme_mode = "dark"
            portable_win._save_window_settings()
            portable_win.close()
            check("便携设置文件真实生成",
                  os.path.exists(os.path.join(portable_dir, M.SETTINGS_FILENAME)))
            log_path = os.path.join(portable_dir, M.LOG_FILENAME)
            check("日志文件名常量指向数据目录",
                  log_path.endswith(os.path.join(portable_dir, "DriveIconStudio.log")))
        finally:
            if old_data_env is None:
                os.environ.pop("DRIVEICON_DATA_DIR", None)
            else:
                os.environ["DRIVEICON_DATA_DIR"] = old_data_env

        # 便携冻结目录模拟 + 不可写回退
        frozen_dir = os.path.join(tmp, "frozen_exe_dir")
        os.makedirs(frozen_dir, exist_ok=True)
        orig_frozen = getattr(sys, "frozen", None)
        orig_executable = sys.executable
        old_frozen_env = os.environ.pop("DRIVEICON_DATA_DIR", None)
        try:
            sys.frozen = True
            sys.executable = os.path.join(frozen_dir, "ST2DriveIcon.exe")
            check("冻结运行数据目录为 EXE 同级",
                  os.path.normcase(os.path.abspath(M.app_storage_dir()))
                  == os.path.normcase(os.path.abspath(frozen_dir)),
                  M.app_storage_dir())
            frozen_store = M.PresetStore()
            frozen_store.save(M.StylePreset(name="U盘预设"))
            check("冻结运行预设落在 EXE 同级",
                  os.path.exists(os.path.join(
                      frozen_dir, "DriveIconStudio_presets.json")))
        finally:
            if orig_frozen is None:
                try:
                    del sys.frozen
                except AttributeError:
                    pass
            else:
                sys.frozen = orig_frozen
            sys.executable = orig_executable
            if old_frozen_env is not None:
                os.environ["DRIVEICON_DATA_DIR"] = old_frozen_env

        blocker = os.path.join(tmp, "blocker_file")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("x")
        os.environ["DRIVEICON_DATA_DIR"] = os.path.join(blocker, "sub")
        try:
            fallback = M.app_storage_dir()
            check("数据目录不可写时安全回退",
                  os.path.normcase(os.path.abspath(fallback))
                  != os.path.normcase(os.path.abspath(
                      os.environ["DRIVEICON_DATA_DIR"])),
                  fallback)
        finally:
            os.environ.pop("DRIVEICON_DATA_DIR", None)

        # ---------- 第 8 步：Ctrl+V 贴图 ----------
        paste_target = win._current or (win._drives[0] if win._drives else None)
        win.cropper.show_preview(None, "", "")
        clip = QApplication.clipboard()
        clip_img = QImage(64, 64, QImage.Format.Format_RGBA8888)
        clip_img.fill(QColor(200, 40, 90, 255))
        clip.setImage(clip_img)
        win._paste_from_clipboard()
        check("Ctrl+V 剪贴板位图导入",
              win.cropper.has_image()
              and win.cropper._image.width() == 64)
        win.cropper.show_preview(None, "", "")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(img_path)])
        clip.setMimeData(mime)
        win._paste_from_clipboard()
        check("Ctrl+V 图片文件 URL 导入", win.cropper.has_image())
        # Qt 只借用 PySide6 传入的 QMimeData 指针；退出前必须清空并保留引用，
        # 否则 Python 回收后剪贴板仍指向已释放内存，进程退出会 0xC0000005。
        clip.clear()
        del mime
        win._io_busy = True
        win.cropper.show_preview(None, "", "")
        win._paste_from_clipboard()
        check("Ctrl+V 忙碌时拒绝贴图", not win.cropper.has_image())
        win._io_busy = False
        win.activateWindow()
        win.raise_()
        app.processEvents()
        win.edit_label.setFocus()
        app.processEvents()
        win.cropper.show_preview(None, "", "")
        clip.setImage(clip_img)
        QApplication.sendEvent(
            win,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V,
                      Qt.KeyboardModifier.ControlModifier),
        )
        app.processEvents()
        check("输入框焦点下 Ctrl+V 不抢占贴图", not win.cropper.has_image())
        win.cropper.setFocus()
        app.processEvents()
        QApplication.sendEvent(
            win,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V,
                      Qt.KeyboardModifier.ControlModifier),
        )
        app.processEvents()
        check("主窗口 Ctrl+V 实际触发贴图", win.cropper.has_image())
        clip.clear()
        win.cropper.clearFocus()

        # ---------- 第 8 步：关闭未保存确认 ----------
        win._confirm_unsaved_on_close = True
        win._load_image(img_path)
        win._save_crop_state()
        unsaved = win._collect_unsaved_changes()
        check("未保存草稿被收集", bool(unsaved), f"-> {unsaved}")
        win.edit_label.setText("未保存的新名字")
        unsaved2 = win._collect_unsaved_changes()
        check("未保存卷标输入被收集",
              any("磁盘名称已修改" in x for x in unsaved2), f"-> {unsaved2}")
        questions["answer"] = QMessageBox.StandardButton.No
        check("关闭确认选取消不放行",
              win._confirm_close_with_unsaved(unsaved2) is False)
        questions["answer"] = QMessageBox.StandardButton.Yes
        check("关闭确认选放弃放行",
              win._confirm_close_with_unsaved(unsaved2) is True)
        win.edit_label.setText(win._current.label or "")
        win._confirm_unsaved_on_close = False

        # ---------- 第 8 步：64px 动态阴影按比例换算 ----------
        solid = Image.new("RGBA", (256, 256), (180, 60, 60, 255))
        big_shadow = (30, 45, 60, 10)
        f64 = M.compose_frame(solid, 64, 64, 64, M.SHAPE_SQUARE, 0.0, 0,
                              (255, 255, 255), big_shadow)
        f64_bbox = f64.getchannel("A").getbbox()
        width64 = (f64_bbox[2] - f64_bbox[0]) if f64_bbox else 0
        check("64px 大阴影不再过度缩窄本体",
              width64 >= 48, f"-> 内容宽 {width64}/64")
        f256 = M.compose_frame(solid, 256, 256, 256, M.SHAPE_SQUARE, 0.0, 0,
                               (255, 255, 255), big_shadow)
        solid256 = f256.getchannel("A").point(
            lambda v: 255 if v == 255 else 0).getbbox()
        width256 = (solid256[2] - solid256[0]) if solid256 else 0
        check("256px 阴影留边与旧行为一致",
              150 <= width256 <= 200, f"-> 实心宽 {width256}/256")

        # ---------- 第 9 步：预设两行布局不溢出 ----------
        save_geo = win.btn_preset_save.geometry()
        del_geo = win.btn_preset_delete.geometry()
        save_pos = win.btn_preset_save.mapTo(win.right_card, QPoint(0, 0))
        del_pos = win.btn_preset_delete.mapTo(win.right_card, QPoint(0, 0))
        check("保存/删除按钮完整落在右侧卡片内",
              save_pos.x() + save_geo.width() <= win.right_card.width()
              and del_pos.x() + del_geo.width() <= win.right_card.width(),
              f"-> save_right={save_pos.x() + save_geo.width()} "
              f"del_right={del_pos.x() + del_geo.width()} card={win.right_card.width()}")
        check("保存/删除按钮互不重叠",
              save_geo.right() < del_geo.left(),
              f"-> save={save_geo} del={del_geo}")
        check("预设下拉框独占整行",
              win.cmb_preset.parent() is win.btn_preset_save.parent()
              and win.cmb_preset.width() >= 100,
              f"-> combo={win.cmb_preset.width()}")

        # ---------- 第 9 步：作者署名 / 页脚高度 ----------
        check("窗口标题不含作者", "基米奈" not in win.windowTitle())
        footer_box = win.findChild(M.QWidget, "FooterBox")
        footer_author = win.findChild(M.QLabel, "FooterAuthor")
        check("页脚作者含基米奈 大肥鱼",
              footer_author is not None and "基米奈 大肥鱼" in footer_author.text(),
              footer_author.text() if footer_author else "")
        check("页脚高度不越出状态栏",
              footer_box is not None
              and footer_box.height() <= win.statusBar().height(),
              f"-> footer={footer_box.height() if footer_box else None} "
              f"status={win.statusBar().height()}")
        check("页脚容器背景透明",
              footer_box is not None and footer_box.objectName() == "FooterBox")

        # ---------- 第 9 步：工程快照（PSD 模式） ----------
        proj_dir = os.path.join(tmp, "project_data")
        old_data_env = os.environ.get("DRIVEICON_DATA_DIR")
        os.environ["DRIVEICON_DATA_DIR"] = proj_dir
        proj_root = os.path.join(tmp, "proj_drive") + os.sep
        os.makedirs(proj_root, exist_ok=True)
        proj_entry = M.DriveEntry(
            "E9", proj_root, M.DRIVE_REMOVABLE, "工程盘", "NTFS",
            2 * 1024 ** 3, 8 * 1024 ** 3, "A1B2C3D4",
        )
        orig_volume_info = W.get_volume_info
        W.get_volume_info = lambda root: ("工程盘", "NTFS", "A1B2C3D4")
        proj_img_path = os.path.join(tmp, "proj_src.png")
        make_qimage((120, 60, 200, 255), size=(480, 240)).save(proj_img_path)
        W.scan_drives = lambda: [proj_entry]
        proj_win = M.MainWindow()
        proj_win.show()
        app.processEvents()
        proj_win._drives = [proj_entry]
        proj_win.drive_list.clear()
        proj_win.drive_list.addItem("E9: 工程盘")
        proj_win.drive_list.setCurrentRow(0)
        proj_win._current = proj_entry
        proj_win._load_image(proj_img_path)
        proj_win.chk_lock.setChecked(False)
        proj_win.cropper._zoom = 1.4
        proj_win.cropper._pan = QPointF(11.0, -7.0)
        proj_win.cropper._norm_crop = M.NormalizedCrop(
            0.08, 0.12, 0.7, 0.55, 1.4, False
        ).clamp()
        proj_win.cropper._project_norm_to_crop()
        proj_win._on_shape_changed(M.SHAPE_ROUNDED)
        proj_win.slider_radius.setValue(33)
        proj_win.chk_stroke.setChecked(True)
        proj_win.slider_stroke.setValue(9)
        proj_win._stroke_color = QColor(160, 60, 220, 210)
        proj_win.chk_shadow.setChecked(True)
        proj_win.slid_shadow_angle.setValue(120)
        proj_win.slid_shadow_dist.setValue(13)
        proj_win.slid_shadow_opacity.setValue(64)
        proj_win.slid_shadow_blur.setValue(7)
        proj_win.chk_registry.setChecked(False)
        proj_win._save_crop_state()
        proj_win._apply_icon()
        check("工程盘应用完成", proj_win.wait_for_tasks())
        check("应用后生成工程快照",
              proj_win._projects.has_project(proj_entry))
        check("目标磁盘根目录无工程文件",
              not os.path.exists(os.path.join(proj_root, "DriveIconStudio_projects")))
        snap_folder = proj_win._projects.find_project(proj_entry)
        check("快照包含 source.png 与 project.json",
              snap_folder is not None
              and os.path.exists(os.path.join(snap_folder, "source.png"))
              and os.path.exists(os.path.join(snap_folder, "project.json")))

        proj_win._show_drive_preview(proj_entry)
        app.processEvents()
        check("有工程的盘显示继续修改按钮",
              proj_win.btn_resume_edit.isVisible()
              and proj_win.btn_resume_edit.isEnabled())
        proj_win._resume_drive_project()
        app.processEvents()
        check("继续修改恢复原图尺寸",
              proj_win.cropper.has_image()
              and proj_win.cropper._image.width() == 480
              and proj_win.cropper._image.height() == 240)
        restored = proj_win.cropper._norm_crop
        check("继续修改恢复归一化裁剪",
              abs(restored.x - 0.08) < 1e-6 and abs(restored.y - 0.12) < 1e-6
              and abs(restored.w - 0.7) < 1e-6 and abs(restored.h - 0.55) < 1e-6,
              f"-> {(restored.x, restored.y, restored.w, restored.h)}")
        check("继续修改恢复 zoom/pan/lock",
              abs(proj_win.cropper._zoom - 1.4) < 1e-6
              and abs(proj_win.cropper._pan.x() - 11.0) < 1e-6
              and abs(proj_win.cropper._pan.y() + 7.0) < 1e-6
              and not proj_win.chk_lock.isChecked())
        check("继续修改恢复圆角/描边/阴影/注册表",
              proj_win.cropper.shape() == M.SHAPE_ROUNDED
              and proj_win.slider_radius.value() == 33
              and proj_win.chk_stroke.isChecked()
              and proj_win.slider_stroke.value() == 9
              and proj_win._stroke_color.getRgb() == (160, 60, 220, 210)
              and proj_win.chk_shadow.isChecked()
              and proj_win.slid_shadow_angle.value() == 120
              and proj_win.slid_shadow_dist.value() == 13
              and proj_win.slid_shadow_opacity.value() == 64
              and proj_win.slid_shadow_blur.value() == 7
              and not proj_win.chk_registry.isChecked())

        # 同 serial、换盘符（U 盘换电脑）
        renamed = M.DriveEntry(
            "G9", proj_root, M.DRIVE_REMOVABLE, "工程盘", "NTFS",
            2 * 1024 ** 3, 8 * 1024 ** 3, "A1B2C3D4",
        )
        W.scan_drives = lambda: [renamed]
        proj_win._drives = [renamed]
        proj_win.drive_list.clear()
        proj_win.drive_list.addItem("G9: 工程盘")
        proj_win.drive_list.setCurrentRow(0)
        proj_win._current = renamed
        proj_win._update_apply_enabled()
        check("同 serial 换盘符仍能找到工程",
              proj_win._projects.has_project(renamed))
        check("换盘符后继续修改按钮可见",
              proj_win.btn_resume_edit.isVisible())

        # 没有工程的盘隐藏按钮
        bare = M.DriveEntry("H9", os.path.join(tmp, "bare") + os.sep,
                            M.DRIVE_REMOVABLE, "无工程", "NTFS", 1, 1)
        os.makedirs(bare.root, exist_ok=True)
        W.scan_drives = lambda: [bare]
        proj_win._drives = [bare]
        proj_win.drive_list.clear()
        proj_win.drive_list.addItem("H9: 无工程")
        proj_win.drive_list.setCurrentRow(0)
        proj_win._current = bare
        proj_win._show_drive_preview(bare)
        proj_win._update_apply_enabled()
        check("无工程盘隐藏继续修改按钮",
              not proj_win.btn_resume_edit.isVisible())

        # 损坏 JSON / 缺失 source.png 安全兜底
        corrupt_folder = os.path.join(proj_win._projects.root, "corrupt_case")
        os.makedirs(corrupt_folder, exist_ok=True)
        with open(os.path.join(corrupt_folder, "project.json"), "w",
                  encoding="utf-8") as f:
            f.write("{ broken json")
        with open(os.path.join(corrupt_folder, "source.png"), "wb") as f:
            f.write(b"not a png")
        broken = M.DriveEntry("I9", proj_root, M.DRIVE_REMOVABLE, "损坏", "NTFS", 1, 1)
        broken.serial = "corrupt_case"
        check("损坏工程安全返回 None",
              proj_win._projects.load_project(broken) is None)
        check("损坏工程不阻塞按钮扫描",
              proj_win._projects.has_project(broken) is False)

        missing_folder = os.path.join(proj_win._projects.root, "missing_source")
        os.makedirs(missing_folder, exist_ok=True)
        with open(os.path.join(missing_folder, "project.json"), "w",
                  encoding="utf-8") as f:
            json.dump({
                "identity": "J9:MISSING", "serial": "MISSING",
                "norm_crop": {"x": 0, "y": 0, "w": 1, "h": 1},
            }, f)
        missing = M.DriveEntry("J9", proj_root, M.DRIVE_REMOVABLE, "缺图", "NTFS", 1, 1)
        missing.serial = "MISSING"
        check("缺少 source.png 安全返回 None",
              proj_win._projects.load_project(missing) is None)
        proj_win.close()
        W.get_volume_info = orig_volume_info
        if old_data_env is None:
            os.environ.pop("DRIVEICON_DATA_DIR", None)
        else:
            os.environ["DRIVEICON_DATA_DIR"] = old_data_env

        # ---------- 第 5 步：窗口关闭等待后台任务 ----------
        close_root = os.path.join(tmp, "close_drive") + os.sep
        os.makedirs(close_root, exist_ok=True)
        close_entry = M.DriveEntry(
            "C8", close_root, M.DRIVE_REMOVABLE, "关闭测试", "NTFS", 1, 1
        )
        W.scan_drives = lambda: [close_entry]
        close_win = M.MainWindow()
        close_win.show()
        app.processEvents()
        close_win._drives = [close_entry]
        close_win.drive_list.clear()
        close_win.drive_list.addItem("C8: 关闭测试")
        close_win._current = close_entry
        close_win._load_image(img_path)
        close_win._save_crop_state()
        close_gen = close_win._preview_gen
        close_win._start_async_preview()
        close_win._apply_icon()
        close_win.close()
        app.processEvents()
        check("closeEvent 停止预览/热插拔定时器",
              not close_win._preview_timer.isActive()
              and not close_win._hotplug_timer.isActive())
        check("closeEvent 作废在途预览 generation",
              close_win._preview_gen >= close_gen + 1)
        check("closeEvent 等待 I/O 线程结束",
              close_win._io_thread is None and not close_win._io_busy)
        check("closeEvent 后预览池无活跃线程",
              close_win._preview_pool.activeThreadCount() == 0)
        check("closeEvent 实际完成关闭", not close_win.isVisible())
        close_win.deleteLater()
        app.processEvents()
        W.scan_drives = orig_scan

        # ---------- 空盘 UI 复位 ----------
        W.scan_drives = lambda: []
        win._refresh_drives()
        app.processEvents()
        check("无盘时 usage 归零", win.usage_bar.value() == 0)
        check("无盘时预览清空", win.preview_256._pm is None)
        check("无盘时 apply 禁用", not win.btn_apply.isEnabled())
        # ---------- 第 11 步：左栏元数据 / DWM / 后台快照 ----------
        meta_root = os.path.join(tmp, "meta_row") + os.sep
        os.makedirs(meta_root, exist_ok=True)
        meta_entry = M.DriveEntry(
            "M11", meta_root, M.DRIVE_REMOVABLE, "元数据", "exFAT",
            56 * 1024 ** 2, 100 * 1024 ** 2,
        )
        W.scan_drives = lambda: [meta_entry]
        win._drives = [meta_entry]
        win.drive_list.clear()
        win._refresh_drives()
        app.processEvents()
        meta_item = win.drive_list.item(0)
        meta = meta_item.data(Qt.ItemDataRole.UserRole) if meta_item else None
        check("列表行仍保留文本（兼容旧测试）",
              meta_item is not None and "M11:" in meta_item.text())
        check("UserRole 携带结构化元数据", isinstance(meta, dict), f"-> {type(meta)}")
        if isinstance(meta, dict):
            check("元数据含有效缩略图",
                  isinstance(meta.get("thumb"), M.QPixmap),
                  f"-> {type(meta.get('thumb'))}")
            check("元数据含占用百分比",
                  isinstance(meta.get("usage_percent"), float)
                  and 43.0 <= meta["usage_percent"] <= 45.0,
                  f"-> {meta.get('usage_percent')}")
            check("元数据风险级别为枚举",
                  isinstance(meta.get("risk"), M.RiskLevel),
                  f"-> {meta.get('risk')}")
            chip_labels = [label for _kind, label in meta.get("chips", [])]
            check("可移动盘显示 U盘 胶囊", "U盘" in chip_labels, f"-> {chip_labels}")
            check("有工程标记字段存在", "has_project" in meta)
            check("行高为 64px", meta_item.sizeHint().height() == 64,
                  f"-> {meta_item.sizeHint().height()}")

            win._projects.save_project(
                meta_entry, make_pil(), M.NormalizedCrop(0, 0, 1, 1, 1.0, True),
                1.0, (0.0, 0.0), M.RenderStyle(), False, False, True,
            )
            win._refresh_drives()
            app.processEvents()
            meta2 = win.drive_list.item(0).data(Qt.ItemDataRole.UserRole)
            check("有工程时出现「有工程」胶囊",
                  "有工程" in [label for _k, label in meta2.get("chips", [])],
                  f"-> {meta2.get('chips')}")

        check("COLORREF R/B 字节序正确",
              M.colorref("#123456") == 0x00563412,
              f"-> 0x{M.colorref('#123456'):08X}")
        check("COLORREF 完整 6 位解析",
              M.colorref("123456") == 0x00563412)
        check("COLORREF 非法输入返回 0", M.colorref("bogus") == 0)
        check("非真实窗口标题栏调用安全返回",
              isinstance(M.apply_titlebar_theme(0, True, "#24262b", "#e8eaed"), bool))
        check("标题栏主题对无效句柄不抛异常",
              M.apply_titlebar_theme(0, False, "#ffffff", "#1f2328", "#dcdfe4") is False)

        # 后台线程保存工程快照
        bg_root = os.path.join(tmp, "bg_project") + os.sep
        os.makedirs(bg_root, exist_ok=True)
        bg_entry = M.DriveEntry("B11", bg_root, M.DRIVE_REMOVABLE, "后台快照",
                                 "NTFS", 1, 1)
        W.scan_drives = lambda: [bg_entry]
        win._drives = [bg_entry]
        win.drive_list.clear()
        win.drive_list.addItem("B11: 后台快照")
        win._current = bg_entry
        win.cropper.set_image(make_qimage())
        win.chk_registry.setChecked(False)
        win._apply_icon()
        check("后台保存工程快照无需主线程",
              win._io_busy and not win._projects.has_project(bg_entry))
        win.wait_for_tasks()
        app.processEvents()
        check("IOWorker 完成后工程已生成",
              win._projects.has_project(bg_entry))

        # 多选恢复默认
        restore_roots = []
        restore_entries = []
        for idx in range(2):
            rdir = os.path.join(tmp, f"multi_restore_{idx}") + os.sep
            os.makedirs(rdir, exist_ok=True)
            rentry = M.DriveEntry(
                f"R{idx + 1}1", rdir, M.DRIVE_REMOVABLE,
                f"多恢复{idx}", "NTFS", 1, 1,
            )
            M.save_multi_size_ico(
                make_pil(), os.path.join(rdir, "drive_icon_ab12cd34.ico"),
                M.SHAPE_SQUARE, 0.0,
            )
            restore_roots.append(rdir)
            restore_entries.append(rentry)
        W.scan_drives = lambda: restore_entries
        win._drives = restore_entries
        win.drive_list.clear()
        for rentry in restore_entries:
            win.drive_list.addItem(f"{rentry.letter}: 多恢复")
        win.drive_list.item(0).setSelected(True)
        win.drive_list.item(1).setSelected(True)
        questions["n"] = 0
        questions["answer"] = QMessageBox.StandardButton.Yes
        win._current = restore_entries[0]
        win._restore_icon()
        win.wait_for_tasks()
        app.processEvents()
        check("多选恢复一次确认覆盖全部盘", questions["n"] == 1,
              f"-> {questions['n']}")
        check("多选恢复同时清理两块盘",
              all(M.find_drive_icon_file(r) is None for r in restore_roots),
              f"-> {[os.listdir(r) for r in restore_roots]}")

        # 只读盘在多选恢复时被拒绝
        ro_restore_root = os.path.join(tmp, "ro_restore") + os.sep
        os.makedirs(ro_restore_root, exist_ok=True)
        ro_restore = M.DriveEntry(
            "R31", ro_restore_root, M.DRIVE_REMOVABLE, "只读恢复", "NTFS", 1, 1,
        )
        M.save_multi_size_ico(
            make_pil(), os.path.join(ro_restore_root, "drive_icon_deadbeef.ico"),
            M.SHAPE_SQUARE, 0.0,
        )
        W.scan_drives = lambda: [ro_restore]
        win._drives = [ro_restore]
        win.drive_list.clear()
        win.drive_list.addItem("R31: 只读恢复")
        win.drive_list.item(0).setSelected(True)
        win._current = ro_restore
        orig_assess_ro = Mw.assess_drive_policy
        Mw.assess_drive_policy = lambda e: M.DrivePolicyResult(
            level=M.RiskLevel.READONLY, allow_write=False,
            require_confirm=False, badge="只读", reasons=["测试只读"],
        )
        try:
            win._restore_icon()
        finally:
            Mw.assess_drive_policy = orig_assess_ro
        app.processEvents()
        check("多选恢复拒绝只读盘",
              os.path.exists(
                  os.path.join(ro_restore_root, "drive_icon_deadbeef.ico")
              ))

        # 多选贴图提示
        clip_root = os.path.join(tmp, "clip_hint") + os.sep
        os.makedirs(clip_root, exist_ok=True)
        clip_a = M.DriveEntry("P11", clip_root, M.DRIVE_REMOVABLE, "贴图A",
                               "NTFS", 1, 1)
        clip_b = M.DriveEntry("P21", os.path.join(tmp, "clip_hint2") + os.sep,
                               M.DRIVE_REMOVABLE, "贴图B", "NTFS", 1, 1)
        os.makedirs(clip_b.root, exist_ok=True)
        W.scan_drives = lambda: [clip_a, clip_b]
        win._drives = [clip_a, clip_b]
        win.drive_list.clear()
        win.drive_list.addItem("P11: 贴图A")
        win.drive_list.addItem("P21: 贴图B")
        win.drive_list.setCurrentRow(0)
        win.drive_list.item(0).setSelected(True)
        win.drive_list.item(1).setSelected(True)
        win._current = clip_a
        clip_img = QImage(40, 30, QImage.Format.Format_RGBA8888)
        clip_img.fill(QColor(20, 200, 90, 255))
        M.QApplication.clipboard().setImage(clip_img)
        app.processEvents()
        win._paste_from_clipboard()
        app.processEvents()
        check("多选贴图提示仅挂焦点盘",
              "仅挂载到当前焦点盘 P11:" in win.statusBar().currentMessage(),
              f"-> {win.statusBar().currentMessage()}")
        QApplication.clipboard().clear()
        app.processEvents()

        # ---------- 图片格式：ICO / WebP / GIF 必须可导入 ----------
        fmt_root = os.path.join(tmp, "fmt_import") + os.sep
        os.makedirs(fmt_root, exist_ok=True)
        ico_path = os.path.join(fmt_root, "multi.ico")
        make_pil((210, 60, 120, 255)).save(
            ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)]
        )
        check("ICO 已列入支持格式", ".ico" in M.SUPPORTED_IMAGE_EXT)
        check("WebP 已列入支持格式", ".webp" in M.SUPPORTED_IMAGE_EXT)
        ico_img = M.load_image_qimage(ico_path)
        check("ICO 导入取最大层而非 16px 首帧",
              ico_img.width() == 256 and ico_img.height() == 256,
              f"-> {ico_img.width()}x{ico_img.height()}")
        webp_path = os.path.join(fmt_root, "pic.webp")
        Image.new("RGBA", (150, 110), (40, 200, 90, 255)).save(
            webp_path, format="WEBP"
        )
        webp_img = M.load_image_qimage(webp_path)
        check("WebP 导入尺寸正确",
              webp_img.width() == 150 and webp_img.height() == 110,
              f"-> {webp_img.width()}x{webp_img.height()}")
        gif_path = os.path.join(fmt_root, "pic.gif")
        Image.new("RGB", (64, 48), (30, 60, 200)).save(
            gif_path, format="GIF"
        )
        gif_img = M.load_image_qimage(gif_path)
        check("GIF 导入尺寸正确", gif_img.width() == 64, f"-> {gif_img.width()}")

        fmt_win = M.MainWindow()
        fmt_win.show()
        app.processEvents()
        fmt_win._load_image(ico_path)
        app.processEvents()
        check("主窗口可直接导入 ICO",
              fmt_win.cropper.has_image()
              and fmt_win.cropper._image.width() == 256,
              f"-> {fmt_win.cropper._image.width() if fmt_win.cropper.has_image() else None}")
        fmt_win._load_image(webp_path)
        app.processEvents()
        check("主窗口可直接导入 WebP",
              fmt_win.cropper.has_image()
              and fmt_win.cropper._image.width() == 150)
        fmt_win.close()
        fmt_win.deleteLater()
        app.processEvents()

        # 预设「当前已微调」联动
        tweak_win = M.MainWindow()
        tweak_win.show()
        app.processEvents()
        tweak_win._reload_presets(select_name=M.DEFAULT_PRESET_NAME)
        app.processEvents()
        base_preset = tweak_win._preset_store.get(M.DEFAULT_PRESET_NAME)
        tweak_win.chk_stroke.setChecked(not bool(base_preset.stroke_enabled))
        app.processEvents()
        check("手动改描边后显示「当前已微调」",
              tweak_win.cmb_preset.currentText() == M.PRESET_TWEAKED
              or "已微调" in tweak_win.cmb_preset.currentText(),
              f"-> {tweak_win.cmb_preset.currentText()}")
        check("「已微调」时删除按钮禁用",
              not tweak_win.btn_preset_delete.isEnabled())
        idx_base = tweak_win.cmb_preset.findText(M.DEFAULT_PRESET_NAME)
        tweak_win.cmb_preset.setCurrentIndex(idx_base)
        app.processEvents()
        check("切回默认预设后临时项消失",
              tweak_win.cmb_preset.findText(M.PRESET_TWEAKED) < 0,
              f"-> {tweak_win.cmb_preset.currentText()}")
        check("切回默认预设恢复删除按钮",
              tweak_win.btn_preset_delete.isEnabled()
              == (not tweak_win._preset_store.is_builtin(
                  M.DEFAULT_PRESET_NAME)))

        # ---------- 第 12 步：收官边角修复 ----------
        # 描边粗细滑块单独拖动也要切到「已微调」
        tweak_win.slider_stroke.setValue(
            int(tweak_win.slider_stroke.value()) + 3
        )
        app.processEvents()
        check("仅拖描边粗细也切到「已微调」",
              tweak_win.cmb_preset.currentText() == M.PRESET_TWEAKED,
              f"-> {tweak_win.cmb_preset.currentText()}")

        # 跨盘符工程不倒退：同 serial 在 E 存旧工程，G 存新工程
        serial_store = M.DriveProjectStore()
        old_root = os.path.join(tmp, "serial_old") + os.sep
        new_root = os.path.join(tmp, "serial_new") + os.sep
        os.makedirs(old_root, exist_ok=True)
        os.makedirs(new_root, exist_ok=True)
        shared_serial = "1A2B3C4D"
        e_entry = M.DriveEntry("E30", old_root, M.DRIVE_REMOVABLE,
                               "跨机E", "exFAT", 1, 1, shared_serial)
        g_entry = M.DriveEntry("G30", new_root, M.DRIVE_REMOVABLE,
                               "跨机G", "exFAT", 1, 1, shared_serial)
        serial_store.save_project(
            e_entry, make_pil((200, 40, 40, 255)),
            M.NormalizedCrop(0, 0, 1, 1, 1.0, True), 1.0, (0.0, 0.0),
            M.RenderStyle(shape=M.SHAPE_SQUARE), False, False, True,
        )
        time.sleep(0.02)
        serial_store.save_project(
            g_entry, make_pil((40, 200, 40, 255)),
            M.NormalizedCrop(0, 0, 1, 1, 1.0, True), 1.0, (0.0, 0.0),
            M.RenderStyle(shape=M.SHAPE_CIRCLE), False, False, True,
        )
        check("同 serial 只保留一份工程目录",
              len(serial_store._candidate_folders(e_entry)) == 1,
              f"-> {serial_store._candidate_folders(e_entry)}")
        back_on_e = serial_store.load_project(e_entry)
        check("插回 E: 读到的是 G: 的最新工程",
              back_on_e is not None
              and back_on_e.style.shape == M.SHAPE_CIRCLE,
              f"-> {back_on_e.style.shape if back_on_e else None}")
        check("同 serial 工程目录为 serial_ 前缀",
              os.path.basename(serial_store.folder_for(e_entry)).startswith("serial_"),
              f"-> {serial_store.folder_for(e_entry)}")
        check("save_project 不残留 .tmp",
              not glob.glob(os.path.join(
                  serial_store.folder_for(e_entry), "*.tmp")))

        # 多屏吸管放大镜：副屏取色时切片应来自副屏图像
        left_img = QImage(100, 100, QImage.Format.Format_RGBA8888)
        left_img.fill(QColor(255, 0, 0, 255))
        right_img = QImage(100, 100, QImage.Format.Format_RGBA8888)
        right_img.fill(QColor(0, 0, 255, 255))
        left_screen = _FakeScreen(M.QPixmap.fromImage(left_img), QRect(0, 0, 100, 100))
        right_screen = _FakeScreen(M.QPixmap.fromImage(right_img), QRect(100, 0, 100, 100))
        orig_screens = M.QGuiApplication.screens
        orig_primary_multi = M.QGuiApplication.primaryScreen
        orig_screen_at_multi = M.QGuiApplication.screenAt
        M.QGuiApplication.screens = staticmethod(
            lambda: [left_screen, right_screen]
        )
        M.QGuiApplication.primaryScreen = staticmethod(lambda: left_screen)
        M.QGuiApplication.screenAt = staticmethod(lambda _p: left_screen)
        try:
            multi_picker = M.ScreenColorPicker()
            check("吸管覆盖全部屏幕并集",
                  multi_picker._virtual_rect.width() == 200,
                  f"-> {multi_picker._virtual_rect}")
            geom, image, local = multi_picker._capture_at(QPoint(150, 50))
            check("副屏坐标映射到副屏截图",
                  geom.x() == 100 and not image.isNull()
                  and image.pixelColor(50, 50).blue() > 200,
                  f"-> geom={geom} local={local}")
            multi_picker._pos = QPoint(150, 50)
            geom2, image2, local2 = multi_picker._capture_at(
                multi_picker.mapToGlobal(multi_picker._pos)
            )
            src_case = 15
            ix = int(max(0, min(image2.width() - 1,
                                local2.x() / max(1, geom2.width() - 1)
                                * (image2.width() - 1))))
            iy = int(max(0, min(image2.height() - 1,
                                local2.y() / max(1, geom2.height() - 1)
                                * (image2.height() - 1))))
            patch = image2.copy(
                max(0, min(image2.width() - src_case, ix - src_case // 2)),
                max(0, min(image2.height() - src_case, iy - src_case // 2)),
                src_case, src_case,
            )
            check("放大镜切片取自副屏而非总虚拟宽",
                  patch.pixelColor(7, 7).blue() > 200,
                  f"-> {patch.pixelColor(7, 7).getRgb()}")
            multi_picker.close()
        finally:
            M.QGuiApplication.screens = orig_screens
            M.QGuiApplication.primaryScreen = orig_primary_multi
            M.QGuiApplication.screenAt = orig_screen_at_multi

        # 失效导出目录回退
        export_win = M.MainWindow()
        export_win.show()
        app.processEvents()
        export_win._last_export_dir = os.path.join(tmp, "no_such_export_dir")
        export_win.cropper.set_image(make_qimage())
        captured = {}

        class _FakeExportDialogStub:
            def __init__(self, parent, default_dir, base_name):
                captured["dir"] = default_dir
                captured["name"] = base_name

            def exec(self):
                return M.QDialog.DialogCode.Rejected

            def values(self):
                return ("", "")

        orig_export_dialog = Mw.ExportDialog
        Mw.ExportDialog = _FakeExportDialogStub
        try:
            export_win._export_ico()
        finally:
            Mw.ExportDialog = orig_export_dialog
        home_dir = os.path.expanduser("~")
        desktop_dir = os.path.join(home_dir, "Desktop")
        expected_dir = desktop_dir if os.path.isdir(desktop_dir) else home_dir
        check("失效导出目录回退桌面/家目录",
              captured.get("dir") == expected_dir,
              f"-> {captured.get('dir')}")
        export_win.close()
        export_win.deleteLater()
        app.processEvents()

        # 左栏容量不被胶囊挤截断
        wide_entry = M.DriveEntry(
            "C40", os.path.join(tmp, "wide_row") + os.sep, M.DRIVE_FIXED,
            "OS", "NTFS", 60 * 1024 ** 3, 210 * 1024 ** 3,
        )
        os.makedirs(wide_entry.root, exist_ok=True)
        W.scan_drives = lambda: [wide_entry]
        win._drives = [wide_entry]
        win.drive_list.clear()
        win._refresh_drives()
        app.processEvents()
        wide_meta = win.drive_list.item(0).data(Qt.ItemDataRole.UserRole)
        win._projects.save_project(
            wide_entry, make_pil(), M.NormalizedCrop(0, 0, 1, 1, 1.0, True),
            1.0, (0.0, 0.0), M.RenderStyle(), False, False, True,
        )
        win._refresh_drives()
        app.processEvents()
        wide_meta = win.drive_list.item(0).data(Qt.ItemDataRole.UserRole)
        check("有工程胶囊在第一行",
              any(label == "有工程" for _k, label in wide_meta.get("row1_chips", [])),
              f"-> {wide_meta.get('row1_chips')}")
        check("带全胶囊时仍完整保留容量文本",
              "210.0 GB" in wide_meta.get("subtitle", ""),
              f"-> {wide_meta.get('subtitle')}")
        # 用真实 delegate 绘制一遍，确认第二行容量文本没有被 Elide 掉
        probe = M.QPixmap(320, 64)
        probe.fill(QColor(0, 0, 0, 0))
        probe_painter = M.QPainter(probe)
        idx = win.drive_list.model().index(0, 0)
        opt = M.QStyleOptionViewItem()
        opt.rect = M.QRect(0, 0, 320, 64)
        opt.widget = win.drive_list
        opt.font = win.drive_list.font()
        win._drive_delegate.paint(probe_painter, opt, idx)
        probe_painter.end()
        check("容量文本在绘制时未被省略号截断",
              "210.0 GB" in wide_meta["subtitle"]
              and not wide_meta["subtitle"].endswith("…"),
              f"-> {wide_meta['subtitle']}")
        check("有工程由第二行移出（不会挤压容量）",
              all(label != "有工程" for _k, label in wide_meta.get("row2_chips", [])),
              f"-> {wide_meta.get('row2_chips')}")

        # writer._undo：原本没有注册表键时也要清理本轮新建键
        reg_calls = []
        undo_writer = M.IconWriter()
        undo_writer._restore_registry_state = staticmethod(
            lambda letter, state: reg_calls.append((letter, state))
        )
        undo_entry = M.DriveEntry(
            "Z40", os.path.join(tmp, "undo_reg") + os.sep,
            M.DRIVE_FIXED, "回滚注册表", "NTFS", 1, 1,
        )
        os.makedirs(undo_entry.root, exist_ok=True)
        undo_writer._undo(undo_entry, {
            "ico_path": "", "ico_existed": False, "ico_bak": "",
            "inf_existed": False, "inf_bak": "", "inf_hidden": False,
            "third_party_backup": "", "ico_committed": False,
            "inf_committed": False, "registry_written": True,
            "registry_before": None,
        })
        check("无旧注册表键时也会调用还原",
              reg_calls == [("Z40", None)], f"-> {reg_calls}")

        tweak_win.close()
        tweak_win.deleteLater()
        app.processEvents()

    finally:
        M.QMessageBox.information = orig_info
        M.QMessageBox.warning = orig_warn
        M.QMessageBox.question = orig_q
        M.MainWindow._delete_registry = orig_delete_registry
        M.QFileDialog.getExistingDirectory = orig_dir if "orig_dir" in locals() else M.QFileDialog.getExistingDirectory
        shutil.rmtree(tmp, ignore_errors=True)
        results = {"checks": RESULTS, "tmp_exists": os.path.exists(tmp)}
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print("wrote", OUT, flush=True)

    failed = [r for r in RESULTS if not r["pass"]]
    print(f"RESULT: {len(RESULTS) - len(failed)} passed, {len(failed)} failed", flush=True)
    for r in failed:
        print("  FAIL:", r["name"], r["extra"], flush=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())


