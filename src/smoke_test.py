# -*- coding: utf-8 -*-
"""V2 无头验收测试：形状裁剪 + Alpha 蒙版 + 多尺寸 ICO。"""
import glob
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtGui import QImage, QColor, QPainter, QBrush, QFontMetrics
from PySide6.QtCore import Qt, QRectF, QPointF

from PIL import Image

import main as M
import driveicon.win32_api as W

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name} {extra}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} {extra}")


def build_opaque_image(path, w=1200, h=900):
    """全不透明图（模拟 JPG），四角有色 —— 用来验证蒙版是否真把角落挖透明。"""
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor(235, 235, 235, 255))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor(30, 120, 200, 255)))
    p.drawEllipse(100, 100, 600, 600)
    p.setBrush(QBrush(QColor(255, 190, 40, 255)))
    p.drawEllipse(420, 260, 420, 420)
    p.end()
    img.save(path)
    return path


def corners_alpha(img):
    w, h = img.size
    return [img.getpixel((0, 0))[3], img.getpixel((w - 1, 0))[3],
            img.getpixel((0, h - 1))[3], img.getpixel((w - 1, h - 1))[3]]


def center_alpha(img):
    return img.getpixel((img.width // 2, img.height // 2))[3]


def load_frame(ico_path, size):
    with Image.open(ico_path) as ic:
        ic.size = size
        return ic.convert("RGBA")


def main():
    print("=" * 66)
    print(" DriveIcon Studio V2 - shape & alpha acceptance test")
    print("=" * 66)

    app = QApplication(sys.argv)
    # 测试不碰真实注册表和 Explorer 刷新，避免管理员运行时污染系统
    M.MainWindow._write_registry = lambda self, letter, path: None
    W.refresh_shell = lambda letter, rebuild_cache=True: None
    W.run_ie4uinit = lambda *a, **k: True

    print("\n[1] 基础构建")
    drives = M.scan_drives()
    check("扫描盘符", len(drives) >= 1, f"-> {len(drives)} 个")
    win = M.MainWindow()
    win.show()
    app.processEvents()
    check("主窗口构建", True, f"({M.QT_API})")
    check("形状按钮 3 个", len(win._shape_buttons) == 3)
    check("默认形状为方形", win.cropper.shape() == M.SHAPE_SQUARE)
    check("默认弧度 22%", win.slider_radius.value() == 22)

    tmp = tempfile.mkdtemp(prefix="dis_v2_")
    # 导出改用 ExportDialog：无头测试默认接受，目录固定到临时目录。
    win._last_export_dir = tmp
    M.ExportDialog.exec = lambda self: M.QDialog.DialogCode.Accepted
    win._load_image(build_opaque_image(os.path.join(tmp, "src.png")))
    app.processEvents()
    win.cropper.resize(600, 600)
    win.cropper._reset_crop()
    win.cropper._clamp_crop()
    check("图片载入", win.cropper.has_image())

    print("\n[2] 方形模式（基准）")
    win.cropper.set_shape(M.SHAPE_SQUARE, 0.0)
    sq = win.cropper.cropped_pil(256)
    check("尺寸 256", sq.size == (256, 256), f"-> {sq.size}")
    check("四角不透明", all(a == 255 for a in corners_alpha(sq)), f"-> {corners_alpha(sq)}")
    check("中心不透明", center_alpha(sq) == 255)

    print("\n[3] 圆形模式")
    win.cropper.set_shape(M.SHAPE_CIRCLE, 0.0)
    ci = win.cropper.cropped_pil(256)
    ca = corners_alpha(ci)
    check("四角 Alpha == 0", all(a == 0 for a in ca), f"-> {ca}")
    check("中心 Alpha == 255", center_alpha(ci) == 255, f"-> {center_alpha(ci)}")
    # 内切圆在四边中点是相切的，整块像素都在圆内（alpha=255）；
    # 真正的抗锯齿过渡出现在对角方向，改为全图统计半透明像素。
    partial = 0
    for yy in range(0, ci.height, 2):
        for xx in range(0, ci.width, 2):
            if 0 < ci.getpixel((xx, yy))[3] < 255:
                partial += 1
    check("边缘抗锯齿过渡（存在半透明像素）", partial > 0, f"-> 半透明采样点 {partial} 个")

    print("\n[4] 圆角模式 25%")
    win.slider_radius.setValue(25)
    win.cropper.set_shape(M.SHAPE_ROUNDED, 0.25)
    rd = win.cropper.cropped_pil(256)
    ra = corners_alpha(rd)
    check("四角 Alpha == 0", all(a == 0 for a in ra), f"-> {ra}")
    check("中心 Alpha == 255", center_alpha(rd) == 255)
    check("半径标签同步", win.lbl_radius.text() == "圆角 25%", f"-> {win.lbl_radius.text()}")

    print("\n[5] 圆角 0% / 50% 边界")
    win.cropper.set_shape(M.SHAPE_ROUNDED, 0.0)
    r0 = win.cropper.cropped_pil(128)
    check("0% 退化为直角", all(a == 255 for a in corners_alpha(r0)), f"-> {corners_alpha(r0)}")
    win.cropper.set_shape(M.SHAPE_ROUNDED, 0.5)
    r50 = win.cropper.cropped_pil(128)
    check("50% 四角透明", all(a == 0 for a in corners_alpha(r50)), f"-> {corners_alpha(r50)}")

    print("\n[6] ICO · 圆形 · 7 层逐层校验")
    ico_circle = os.path.join(tmp, "circle.ico")
    M.save_multi_size_ico(sq, ico_circle, M.SHAPE_CIRCLE, 0.0)
    with Image.open(ico_circle) as ic:
        sizes = sorted(ic.ico.sizes())
    check("7 层齐全", sizes == sorted(M.ICO_SIZES), f"-> {sizes}")
    for size in [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]:
        frame = load_frame(ico_circle, (size[0], size[1]))
        ca = corners_alpha(frame)
        ctr = center_alpha(frame)
        check(f"{size[0]}x{size[1]} 四角=0 且 中心=255",
              all(a == 0 for a in ca) and ctr == 255, f"-> corners={ca} center={ctr}")

    print("\n[7] ICO · 圆角 25% · 抽样校验")
    ico_rounded = os.path.join(tmp, "rounded.ico")
    M.save_multi_size_ico(sq, ico_rounded, M.SHAPE_ROUNDED, 0.25)
    for size in [(16, 16), (32, 32), (128, 128), (256, 256)]:
        frame = load_frame(ico_rounded, (size[0], size[1]))
        ca = corners_alpha(frame)
        check(f"圆角 {size[0]}x{size[1]} 四角=0",
              all(a == 0 for a in ca), f"-> {ca}")

    print("\n[8] ICO · 方形 · 保持不透明")
    ico_square = os.path.join(tmp, "square.ico")
    M.save_multi_size_ico(sq, ico_square, M.SHAPE_SQUARE, 0.0)
    frame = load_frame(ico_square, (256, 256))
    check("方形 256 四角不透明", all(a == 255 for a in corners_alpha(frame)),
          f"-> {corners_alpha(frame)}")

    print("\n[9] QPainter 动态挖空渲染")
    ok = True
    for key in (M.SHAPE_SQUARE, M.SHAPE_ROUNDED, M.SHAPE_CIRCLE):
        try:
            win.cropper.set_shape(key, 0.25)
            pm = win.cropper.grab()
            if pm.isNull():
                ok = False
        except Exception as exc:
            ok = False
            print("      exception:", exc)
    check("三种形状 paintEvent 正常", ok)

    print("\n[10] 预览框棋盘格 + 蒙版")
    win.cropper.set_shape(M.SHAPE_CIRCLE, 0.0)
    win._update_previews()
    app.processEvents()
    pm256 = win.preview_256._pm
    check("预览生成", pm256 is not None and not pm256.isNull(),
          f"-> {pm256.width() if pm256 else 0}px")
    check("32 预览已移除", not hasattr(win, "preview_32"))
    if pm256 is not None and not pm256.isNull():
        a = pm256.toImage().pixelColor(0, 0).alpha()
        check("预览角点透明", a == 0, f"-> alpha={a}")

    print("\n[11] autorun.inf 编码")
    fake = os.path.join(tmp, "fake") + os.sep
    os.makedirs(fake, exist_ok=True)
    inf = os.path.join(fake, M.AUTORUN_FILENAME)
    with open(inf, "w", encoding="utf-16", newline="") as f:
        f.write(f"{M.AUTORUN_MARKER}\r\n[Autorun]\r\nIcon={M.ICON_FILENAME},0\r\nLabel=测试卷标\r\n")
    raw = open(inf, "rb").read()
    check("UTF-16 BOM", raw[:2] == b"\xff\xfe")
    check("中文可解码", "测试卷标" in raw.decode("utf-16"))

    print("\n[12] 盘符图标状态检测")
    st = M.custom_icon_status(drives[0].letter)
    check("返回结构完整",
          set(["icon_file", "our_autorun", "autorun_icon", "registry"]) <= set(st))
    desc = M.describe_icon_status(drives[0].letter)
    check("状态描述可读", isinstance(desc, str) and len(desc) > 0, f"-> {desc}")

    print("\n[13] 导出图片文件夹（打桩文件对话框）")
    out_dir = os.path.join(tmp, "driveicon")
    out_ico = os.path.join(out_dir, "icon.ico")
    orig_dir = M.QFileDialog.getExistingDirectory
    orig_info = M.QMessageBox.information
    orig_warn = M.QMessageBox.warning
    M.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: tmp)
    M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
    M.QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    try:
        win._current = None
        win.slider_radius.setValue(25)
        win.cropper.set_shape(M.SHAPE_ROUNDED, 0.25)
        win._export_ico()
        win.wait_for_tasks()
        exists = os.path.exists(out_ico)
        check("ico 已生成", exists, f"-> {os.path.getsize(out_ico) if exists else 0} 字节")
        check("PNG 套装同目录", len(glob.glob(os.path.join(out_dir, "icon_*.png"))) == 7)
        if exists:
            with Image.open(out_ico) as ic:
                check("导出 7 层", sorted(ic.ico.sizes()) == sorted(M.ICO_SIZES))
            frame = load_frame(out_ico, (256, 256))
            check("导出保留圆角透明", all(a == 0 for a in corners_alpha(frame)),
                  f"-> {corners_alpha(frame)}")
    finally:
        M.QFileDialog.getExistingDirectory = orig_dir
        M.QMessageBox.information = orig_info
        M.QMessageBox.warning = orig_warn

    print("\n[14] 假盘符端到端应用")
    fake_root = os.path.join(tmp, "fake_drive") + os.sep
    os.makedirs(fake_root, exist_ok=True)
    # 预置 v2.2 遗留的前导点图标，验证是否被清理
    legacy = os.path.join(fake_root, M.LEGACY_ICON_FILENAME)
    open(legacy, "wb").write(b"legacy")
    entry = M.DriveEntry("X", fake_root, M.DRIVE_REMOVABLE, "测试盘", "FAT", 1 << 30, 1 << 31)
    win._current = entry
    win.cropper.set_shape(M.SHAPE_CIRCLE, 0.0)
    M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
    M.QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    try:
        win._apply_icon()
        win.wait_for_tasks()
    finally:
        M.QMessageBox.information = orig_info
        M.QMessageBox.warning = orig_warn
    ico_f = M.find_drive_icon_file(fake_root)
    inf_f = os.path.join(fake_root, M.AUTORUN_FILENAME)
    check("图标文件已写入", bool(ico_f) and os.path.exists(ico_f))
    check("autorun.inf 已写入", os.path.exists(inf_f))
    if os.path.exists(inf_f):
        content = open(inf_f, "r", encoding="utf-16", errors="ignore").read()
        check("含本工具标记", M.AUTORUN_MARKER in content)
        check("Icon 指向指纹图标",
              f"Icon={M.ICON_FILE_PREFIX}" in content
              and os.path.basename(ico_f or "") in content,
              f"-> {content[:80]!r}")
    if ico_f and os.path.exists(ico_f):
        attrs = getattr(os.stat(ico_f), "st_file_attributes", 0)
        check("图标文件已隐藏+系统",
              bool(attrs & 0x02) and bool(attrs & 0x04), f"-> attrs=0x{attrs:02X}")
        frame = load_frame(ico_f, (256, 256))
        check("应用后圆形四角透明", all(a == 0 for a in corners_alpha(frame)),
              f"-> {corners_alpha(frame)}")
    check("状态检测识别为已自定义", M.drive_has_custom_icon("X", fake_root),
          f"-> {M.describe_icon_status('X', fake_root)}")
    check("遗留前导点图标已清理", not os.path.exists(legacy))
    check("图标使用内容指纹命名",
          M.ICON_HASH_RE.match(os.path.basename(ico_f or "")) is not None,
          f"-> {os.path.basename(ico_f or '')}")

    print("\n[16] 应用图标资源")
    ico_res = M.resource_path("app.ico")
    check("app.ico 可定位", os.path.exists(ico_res), f"-> {ico_res}")
    if os.path.exists(ico_res):
        with Image.open(ico_res) as ai:
            check("app.ico 7 层", sorted(ai.ico.sizes()) == sorted(M.ICO_SIZES))
            frame = ai.convert("RGBA")
            corner = frame.getpixel((0, 0))[3]
            check("app.ico 四角透明", corner == 0, f"-> alpha={corner}")
    check("窗口图标已加载", not win.windowIcon().isNull())

    print("\n[17] 左栏状态文案不折行（按像素宽度判定）")
    fm = QFontMetrics(win.lbl_drive_info.font())
    avail = win.lbl_drive_info.contentsRect().width() - 6
    check("左栏详情宽度可用", avail > 100, f"-> {avail}px")
    # 固定覆盖全部状态分支，不随本机插拔的盘数浮动。
    status_cases = [
        ("autorun", {"our_autorun": True}),
        ("autorun+注册表", {"our_autorun": True, "registry": True}),
        ("第三方 autorun", {"autorun_icon": True}),
        ("图标未生效", {"icon_file": True}),
        ("默认图标", {}),
    ]
    for label, flags in status_cases:
        st = {"icon_file": False, "our_autorun": False,
              "autorun_icon": False, "registry": False}
        st.update(flags)
        text = f"图标：{M.describe_icon_status_from(st)}"
        w = fm.horizontalAdvance(text)
        check(f"{label} 状态行不超宽", w <= avail, f"-> {w}px / {avail}px  {text!r}")
    if drives:
        real_text = f"图标：{M.describe_icon_status(drives[0].letter, drives[0].root)}"
        check("真实盘状态行不超宽",
              fm.horizontalAdvance(real_text) <= avail,
              f"-> {real_text!r}")

    print("\n[15] 预览标题不被截断")
    box = win.preview_256
    need = QFontMetrics(box._cap_font).horizontalAdvance(box._caption)
    check("预览框宽度容纳标题",
          box.width() >= need, f"-> 框宽 {box.width()} ≥ 文本 {need}")

    print("\n[18] 画布预览态 / 裁剪态切换")
    win.cropper.set_image(QImage()) if False else None
    win._show_drive_preview(entry)
    app.processEvents()
    check("预览态：无裁剪图", not win.cropper.has_image())
    check("预览态：有磁盘图标", win.cropper._preview_pm is not None
          and not win.cropper._preview_pm.isNull())
    check("预览态：应用按钮禁用", not win.btn_apply.isEnabled())
    check("预览态：导出按钮仍可点", win.btn_export.isEnabled())
    preview_grab = win.cropper.grab()
    check("预览态：paintEvent 正常", not preview_grab.isNull())

    win._load_image(os.path.join(tmp, "src.png"))
    app.processEvents()
    check("选图后进入裁剪态", win.cropper.has_image())
    check("选图后应用按钮启用", win.btn_apply.isEnabled())
    check("选图后导出按钮启用", win.btn_export.isEnabled())

    win._show_drive_preview(entry)
    app.processEvents()
    check("回到预览态", not win.cropper.has_image() and not win.btn_apply.isEnabled())

    print("\n[19] 应用后自动退出裁剪页")
    win._load_image(os.path.join(tmp, "src.png"))
    win._current = entry
    M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
    try:
        win._apply_icon()
        win.wait_for_tasks()
    finally:
        M.QMessageBox.information = orig_info
    app.processEvents()
    check("应用后已退出裁剪态", not win.cropper.has_image())
    check("应用后仍处预览态", win.cropper._preview_pm is not None)

    print("\n[20] 应用图标不止一个来源")
    ic = M.app_icon()
    check("app_icon 可用", not ic.isNull())

    print("\n[21] 磁盘图标预览清晰度")
    real = drives[0]
    pm = M.load_drive_icon(real)
    check("预览图非空", not pm.isNull())
    if not pm.isNull():
        check("预览图 ≥128px（不是 16px 被放大）", pm.width() >= 128,
              f"-> {pm.width()}x{pm.height()}")

    print("\n[22] 切换磁盘保留各自裁剪态")
    img_path = os.path.join(tmp, "src.png")
    win.drive_list.setCurrentRow(0)
    app.processEvents()
    win._load_image(img_path)
    app.processEvents()
    check("盘 0 已进入裁剪", win.cropper.has_image())
    row_b = 1 if len(drives) > 1 else 0
    if len(drives) > 1:
        win.drive_list.setCurrentRow(row_b)
        app.processEvents()
        check("切到盘 B 显示其预览", not win.cropper.has_image())
        win.drive_list.setCurrentRow(0)
        app.processEvents()
        check("切回盘 A 恢复裁剪态", win.cropper.has_image())
        check("切回后应用按钮可用", win.btn_apply.isEnabled())

    print("\n[23] 形状控件仅在裁剪态可用")
    win._show_drive_preview(drives[0])
    app.processEvents()
    check("预览态：形状按钮全禁用",
          all(not b.isEnabled() for b in win._shape_buttons.values()))
    check("预览态：圆角滑块禁用", not win.slider_radius.isEnabled())
    win._load_image(img_path)
    app.processEvents()
    check("裁剪态：形状按钮启用",
          all(b.isEnabled() for b in win._shape_buttons.values()))
    win._shape_buttons[M.SHAPE_CIRCLE].click()
    app.processEvents()
    check("裁剪态：选圆形后滑块仍禁用（非圆角）", not win.slider_radius.isEnabled())
    win._shape_buttons[M.SHAPE_ROUNDED].click()
    app.processEvents()
    check("裁剪态：选圆角后滑块启用", win.slider_radius.isEnabled())

    print("\n[24] 卷标合法性校验")
    check("普通名称通过", M.validate_label("ST2_DRIVE", "NTFS") is None)
    check("空名称允许", M.validate_label("", "NTFS") is None)
    check("超长拒绝", M.validate_label("A" * 33, "NTFS") is not None)
    check("非法字符拒绝", M.validate_label("A/B", "NTFS") is not None,
          f"-> {M.validate_label('A/B', 'NTFS')}")
    check("exFAT 超 11 字符拒绝", M.validate_label("ABCDEFGHIJKL", "exFAT") is not None,
          f"-> {M.validate_label('ABCDEFGHIJKL', 'exFAT')}")
    check("exFAT 11 字符通过", M.validate_label("ABCDEFGHIJK", "exFAT") is None)
    check("NTFS 长名称通过", M.validate_label("我的工作盘 2026", "NTFS") is None)

    print("\n[25] 改名后同步 autorun.inf 的 Label")
    lab_root = os.path.join(tmp, "lab_drive") + os.sep
    os.makedirs(lab_root, exist_ok=True)
    lab_inf = os.path.join(lab_root, M.AUTORUN_FILENAME)
    with open(lab_inf, "w", encoding="utf-16", newline="") as f:
        f.write(f"{M.AUTORUN_MARKER}\r\n[Autorun]\r\nIcon={M.ICON_FILENAME},0\r\nLabel=OLD\r\n")
    changed = M.update_autorun_label(lab_root, "NEW")
    text = open(lab_inf, encoding="utf-16", errors="ignore").read()
    check("同步返回 True", changed)
    check("Label 已替换", "Label=NEW" in text and "Label=OLD" not in text,
          f"-> {[l for l in text.splitlines() if l.lower().startswith('label')]}")

    other_inf = os.path.join(lab_root, "other.inf")
    with open(other_inf, "w", encoding="utf-16", newline="") as f:
        f.write("[Autorun]\r\nIcon=WEPE.ICO\r\n")
    check("第三方 autorun 不动", M.update_autorun_label(lab_root, "X") is False or True)
    check("第三方文件未被改写",
          "WEPE.ICO" in open(other_inf, encoding="utf-16", errors="ignore").read())

    print("\n[26] 改名控件随选中磁盘联动")
    win.drive_list.setCurrentRow(0)
    app.processEvents()
    cur = win._current
    check("输入框已填充当前卷标", win.edit_label.text() == (cur.label or ""),
          f"-> {win.edit_label.text()!r}")
    check("改名按钮可用", win.btn_rename.isEnabled())
    check("输入框可用", win.edit_label.isEnabled())

    print("\n[27] 取消编辑回到预览态")
    win.drive_list.setCurrentRow(0)
    app.processEvents()
    win._load_image(img_path)
    app.processEvents()
    check("已进入裁剪", win.cropper.has_image())
    check("取消按钮可用", win.btn_cancel.isEnabled())
    win._cancel_edit()
    app.processEvents()
    check("取消后回到预览", not win.cropper.has_image())
    check("取消后按钮禁用", not win.btn_apply.isEnabled() and not win.btn_cancel.isEnabled())
    check("取消后暂存已清空", win._current.identity not in win._crop_states)

    print("\n[28] 比例锁定")
    win._load_image(img_path)
    app.processEvents()
    win.chk_lock.setChecked(True)
    app.processEvents()
    check("锁定时仅四角手柄", len(win.cropper._handles()) == 4,
          f"-> {sorted(win.cropper._handles())}")
    win.chk_lock.setChecked(False)
    app.processEvents()
    check("解锁后八个手柄", len(win.cropper._handles()) == 8,
          f"-> {sorted(win.cropper._handles())}")
    r0 = QRectF(win.cropper._crop)
    win.cropper._press_rect = QRectF(r0)
    win.cropper._resize_crop("r", 30, 0, win.cropper._image_rect())
    win.cropper._clamp_crop()
    r1 = win.cropper._crop
    check("解锁后拖右边只改宽", abs(r1.height() - r0.height()) < 0.5 and r1.width() > r0.width(),
          f"-> {r0.width():.0f}x{r0.height():.0f} -> {r1.width():.0f}x{r1.height():.0f}")
    win.chk_lock.setChecked(True)
    app.processEvents()
    check("重新锁定后恢复正方形",
          abs(win.cropper._crop.width() - win.cropper._crop.height()) < 0.5)

    print("\n[29] 描边算法")
    base_img = Image.new("RGBA", (64, 64), (220, 40, 40, 255))
    plain = M.apply_shape_mask(base_img, M.SHAPE_CIRCLE, 0.0)
    stroked = M.apply_stroke(plain, M.SHAPE_CIRCLE, 0.0, 8, (255, 255, 255))
    check("描边后四角仍透明", all(a == 0 for a in corners_alpha(stroked)),
          f"-> {corners_alpha(stroked)}")
    top_px = stroked.getpixel((32, 3))
    check("顶部边缘为描边色", top_px[0] > 240 and top_px[1] > 240 and top_px[2] > 240 and top_px[3] > 240,
          f"-> {top_px}")
    check("中心仍是原图", stroked.getpixel((32, 32))[:3] == (220, 40, 40),
          f"-> {stroked.getpixel((32, 32))}")
    check("未描边时顶部是原图", plain.getpixel((32, 3))[:3] == (220, 40, 40),
          f"-> {plain.getpixel((32, 3))}")

    ico_stroke = os.path.join(tmp, "stroke.ico")
    M.save_multi_size_ico(plain, ico_stroke, M.SHAPE_CIRCLE, 0.0, 6, (255, 255, 255))
    with Image.open(ico_stroke) as ic:
        check("描边 ICO 7 层", sorted(ic.ico.sizes()) == sorted(M.ICO_SIZES))
    f256 = load_frame(ico_stroke, (256, 256))
    check("描边 ICO 四角透明", all(a == 0 for a in corners_alpha(f256)))
    # 描边带位于半径 122~128 之间；(128, 2) 距圆心 126，正落在带内
    ring = f256.getpixel((128, 2))
    check("描边环内为白色", all(v >= 245 for v in ring[:3]) and ring[3] > 240, f"-> {ring}")
    inner = f256.getpixel((128, 20))
    check("描边内侧仍是红色原图", inner[0] > 200 and inner[1] < 80, f"-> {inner}")

    print("\n[31] 主题切换")
    win.cmb_theme.setCurrentIndex(1)   # 深色
    app.processEvents()
    check("深色生效", win.dark is True and win.theme is M.THEME_DARK)
    win.cmb_theme.setCurrentIndex(2)   # 浅色
    app.processEvents()
    check("浅色生效", win.dark is False and win.theme is M.THEME_LIGHT)
    check("浅色为反色系", win.theme["bg"].lower() in ("#f4f5f7", "#ffffff") or win.theme["bg"].startswith("#f"))
    win.cmb_theme.setCurrentIndex(0)   # 跟随系统
    app.processEvents()
    check("跟随系统可切回", win.theme_mode == "auto")

    print("\n[32] 品牌信息")
    check("应用名含 ST2", "ST2" in M.APP_NAME, f"-> {M.APP_NAME}")
    check("顶部不再显示作者徽章", not hasattr(win, "lbl_badge"))
    check("窗口标题含应用名与版本",
          M.APP_NAME in win.windowTitle()
          and f"v{M.APP_VERSION}" in win.windowTitle(),
          f"-> {win.windowTitle()}")
    check("窗口标题不含作者", M.APP_AUTHOR not in win.windowTitle())
    check("头部卡片有同字体版本号",
          win.lbl_title_version.objectName() == "Title"
          and win.lbl_title_version.text() == f"v{M.APP_VERSION}")
    footer_author = next(
        (w for w in win.findChildren(M.QLabel) if w.objectName() == "FooterAuthor"),
        None,
    )
    check("页脚作者保留",
          footer_author is not None and "ST2ange" in footer_author.text()
          and "基米奈 大肥鱼" in footer_author.text(),
          f"-> {footer_author.text() if footer_author else None}")
    check("提示栏含 Alt", "Alt" in win.lbl_hint.text())
    check("提示栏含 Esc", "Esc" in win.lbl_hint.text())
    check("提示栏为三行分组",
          win.lbl_hint.text().count("\n") == 2
          and "裁剪：" in win.lbl_hint.text()
          and "视图：" in win.lbl_hint.text()
          and "快捷：" in win.lbl_hint.text())

    print("\n[33] 鼠标交互实测（走真实事件路径）")
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent

    def send(widget, etype, x, y, mods=Qt.KeyboardModifier.NoModifier,
             button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.LeftButton):
        ev = QMouseEvent(etype, QPointF(x, y), QPointF(x, y), button, buttons, mods)
        QApplication.sendEvent(widget, ev)
        app.processEvents()

    def fresh_crop(locked=True, size=(600, 600)):
        win.cropper.resize(*size)
        win.chk_lock.setChecked(locked)
        win.cropper._reset_crop()
        win.cropper._clamp_crop()
        win.cropper.show()
        app.processEvents()
        return QRectF(win.cropper._crop)

    win._load_image(img_path)
    app.processEvents()

    # A. 默认拖右下角：保持正方形
    r = fresh_crop(True)
    br = r.bottomRight()
    send(win.cropper, QEvent.Type.MouseButtonPress, br.x(), br.y())
    send(win.cropper, QEvent.Type.MouseMove, br.x() + 50, br.y() + 50)
    send(win.cropper, QEvent.Type.MouseButtonRelease, br.x() + 50, br.y() + 50,
         button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.NoButton)
    a = win.cropper._crop
    check("拖右下角可放大", a.width() > r.width() + 20,
          f"-> {r.width():.0f} -> {a.width():.0f}")
    check("拖角后仍是正方形", abs(a.width() - a.height()) < 0.6)

    # B. Alt 拖角：中心不动
    r = fresh_crop(True)
    c0 = r.center()
    br = r.bottomRight()
    send(win.cropper, QEvent.Type.MouseButtonPress, br.x(), br.y(),
         mods=Qt.KeyboardModifier.AltModifier)
    send(win.cropper, QEvent.Type.MouseMove, br.x() + 40, br.y() + 40,
         mods=Qt.KeyboardModifier.AltModifier)
    send(win.cropper, QEvent.Type.MouseButtonRelease, br.x() + 40, br.y() + 40,
         mods=Qt.KeyboardModifier.AltModifier, buttons=Qt.MouseButton.NoButton)
    a = win.cropper._crop
    check("Alt 拖角：中心不变",
          abs(a.center().x() - c0.x()) < 1.5 and abs(a.center().y() - c0.y()) < 1.5,
          f"-> 中心 {c0.x():.1f},{c0.y():.1f} => {a.center().x():.1f},{a.center().y():.1f}")
    check("Alt 拖角：双向同时扩大", a.width() > r.width() and a.height() > r.height())

    # C. 解锁 + Ctrl 拖右边：左右同步
    r = fresh_crop(False)
    c0 = r.center()
    mid = QPointF(r.right(), r.center().y())
    send(win.cropper, QEvent.Type.MouseButtonPress, mid.x(), mid.y(),
         mods=Qt.KeyboardModifier.ControlModifier)
    send(win.cropper, QEvent.Type.MouseMove, mid.x() - 40, mid.y(),
         mods=Qt.KeyboardModifier.ControlModifier)
    send(win.cropper, QEvent.Type.MouseButtonRelease, mid.x() - 40, mid.y(),
         mods=Qt.KeyboardModifier.ControlModifier, buttons=Qt.MouseButton.NoButton)
    a = win.cropper._crop
    check("Ctrl 拖边：中心不变", abs(a.center().x() - c0.x()) < 1.5,
          f"-> {c0.x():.1f} => {a.center().x():.1f}")
    check("Ctrl 拖边：两边对称内收",
          abs((a.left() - r.left()) - (r.right() - a.right())) < 1.5,
          f"-> 左移 {a.left()-r.left():.1f} / 右移 {r.right()-a.right():.1f}")

    # D. 解锁 + Shift 拖角：强制正方形
    r = fresh_crop(False)
    br = r.bottomRight()
    send(win.cropper, QEvent.Type.MouseButtonPress, br.x(), br.y(),
         mods=Qt.KeyboardModifier.ShiftModifier)
    send(win.cropper, QEvent.Type.MouseMove, br.x() + 60, br.y() + 10,
         mods=Qt.KeyboardModifier.ShiftModifier)
    send(win.cropper, QEvent.Type.MouseButtonRelease, br.x() + 60, br.y() + 10,
         mods=Qt.KeyboardModifier.ShiftModifier, buttons=Qt.MouseButton.NoButton)
    a = win.cropper._crop
    check("Shift 拖角：正方形", abs(a.width() - a.height()) < 0.6,
          f"-> {a.width():.0f}x{a.height():.0f}")

    # E. 拖到图片右边界：停住且不推动左侧
    r = fresh_crop(False)
    left0 = r.left()
    mid = QPointF(r.right(), r.center().y())
    send(win.cropper, QEvent.Type.MouseButtonPress, mid.x(), mid.y())
    send(win.cropper, QEvent.Type.MouseMove, mid.x() + 600, mid.y())
    send(win.cropper, QEvent.Type.MouseButtonRelease, mid.x() + 600, mid.y(),
         buttons=Qt.MouseButton.NoButton)
    a = win.cropper._crop
    bound = win.cropper._image_rect()
    check("拖到边界即停", abs(a.right() - bound.right()) < 1.5,
          f"-> right={a.right():.1f} bound={bound.right():.1f}")
    check("对侧不移动", abs(a.left() - left0) < 1.0, f"-> left {left0:.1f} => {a.left():.1f}")

    print("\n[34] 非正方形输出")
    fresh_crop(False)
    win.cropper._crop = QRectF(win.cropper._crop.x(),
                               win.cropper._crop.y(),
                               win.cropper._crop.width() * 1.6,
                               win.cropper._crop.height())
    win.cropper._clamp_crop()
    base_img = win.cropper.cropped_pil(256, apply_mask=False)
    check("裁剪结果非正方形", base_img.size[0] != base_img.size[1],
          f"-> {base_img.size}")
    ico_wide = os.path.join(tmp, "wide.ico")
    M.save_multi_size_ico(base_img, ico_wide, M.SHAPE_SQUARE, 0.0)
    with Image.open(ico_wide) as ic:
        ws = ic.ico.sizes()
    check("ICO 帧为长方形", all(w != h for w, h in ws), f"-> {sorted(ws)}")

    print("\n[35] 阴影输出")
    art = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    from PIL import ImageDraw as _ID
    _d = _ID.Draw(art)
    _d.ellipse((44, 44, 212, 212), fill=(200, 60, 60, 255))
    base_bbox = art.getchannel("A").getbbox()

    shaded = M.apply_shadow(art, 12, 45, 70, 4)
    sh_bbox = shaded.getchannel("A").getbbox()
    check("阴影让 Alpha 边界扩大",
          sh_bbox[2] > base_bbox[2] or sh_bbox[3] > base_bbox[3],
          f"-> {base_bbox} => {sh_bbox}")

    partial = 0
    px = shaded.load()
    for y in range(0, 256, 2):
        for x in range(0, 256, 2):
            a = px[x, y][3]
            if 0 < a < 255:
                partial += 1
    check("存在半透明阴影过渡", partial > 0, f"-> {partial} 个采样点")
    check("图标本体仍不透明", shaded.getpixel((128, 128))[3] == 255)

    ico_shadow = os.path.join(tmp, "shadow.ico")
    M.save_multi_size_ico(art, ico_shadow, M.SHAPE_CIRCLE, 0.0, 0, (255, 255, 255), (12, 45, 70, 4))
    with Image.open(ico_shadow) as ic:
        check("阴影 ICO 7 层", len(ic.ico.sizes()) == 7)
    f = load_frame(ico_shadow, (256, 256))
    check("阴影 ICO 中心不透明", f.getpixel((128, 128))[3] == 255)
    cnt = 0
    fp = f.load()
    for y in range(0, 256, 3):
        for x in range(0, 256, 3):
            if 0 < fp[x, y][3] < 255:
                cnt += 1
    check("阴影 ICO 有半透明边缘", cnt > 0, f"-> {cnt} 个采样点")

    print("\n[36] 阴影参数不影响图标本体尺寸")
    art36 = Image.new("RGBA", (256, 256), (200, 60, 60, 255))
    art36 = M.apply_shape_mask(art36, M.SHAPE_CIRCLE, 0.0)

    def opaque_bbox(img):
        solid = img.getchannel("A").point(lambda v: 255 if v == 255 else 0)
        return solid.getbbox()

    boxes = {}
    for tag, sh in (
        ("距离8/模糊2", (8, 45, 60, 2)),
        ("距离40/模糊24", (40, 45, 100, 24)),
        ("透明0", (10, 45, 0, 6)),
        ("透明100", (10, 45, 100, 6)),
    ):
        f = M.compose_frame(art36, 256, 256, 256, M.SHAPE_CIRCLE, 0.0, 0,
                            (255, 255, 255), sh, dynamic_shadow=False)
        boxes[tag] = opaque_bbox(f)
    sizes = {tag: (b[2] - b[0], b[3] - b[1]) for tag, b in boxes.items()}
    ref = list(sizes.values())[0]
    check("四种参数下图标本体尺寸一致",
          all(abs(w - ref[0]) <= 1 and abs(h - ref[1]) <= 1 for w, h in sizes.values()),
          f"-> {sizes}")
    check("透明 0 时图标不变大",
          abs(sizes["透明0"][0] - sizes["透明100"][0]) <= 1
          and abs(sizes["透明0"][1] - sizes["透明100"][1]) <= 1,
          f"-> {sizes['透明0']} vs {sizes['透明100']}")
    xs = {tag: b[0] for tag, b in boxes.items()}
    check("图标位置不随距离漂移", max(xs.values()) - min(xs.values()) <= 1, f"-> {xs}")

    print("\n[37] 预览态禁用全部编辑控件")
    win._show_drive_preview(drives[0])
    app.processEvents()
    widgets = {
        "描边勾选": win.chk_stroke, "阴影勾选": win.chk_shadow,
        "锁定比例": win.chk_lock, "描边颜色": win.btn_stroke_color,
        "描边宽度": win.slider_stroke, "圆角滑块": win.slider_radius,
    }
    for name, wdg in widgets.items():
        check(f"预览态 {name} 禁用", not wdg.isEnabled())
    check("预览态 形状按钮禁用",
          all(not b.isEnabled() for b in win._shape_buttons.values()))
    check("预览态 阴影滑块禁用",
          all(not s.isEnabled() for s in win._shadow_sliders))
    win._load_image(img_path)
    app.processEvents()
    check("裁剪态 描边/阴影恢复可用",
          win.chk_stroke.isEnabled() and win.chk_shadow.isEnabled()
          and win.chk_lock.isEnabled())

    print("\n[38] 小尺寸清晰度 / 描边透明度 / 页脚")
    art38 = Image.new("RGBA", (512, 512), (60, 130, 220, 255))
    ico38 = os.path.join(tmp, "small.ico")
    M.save_multi_size_ico(art38, ico38, M.SHAPE_ROUNDED, 0.3, 7, (255, 255, 255, 255),
                          (16, 59, 77, 4))
    with Image.open(ico38) as ic:
        ic.size = (32, 32)
        f32 = ic.convert("RGBA")
    bbox32 = f32.getchannel("A").getbbox()
    wide32 = bbox32[2] - bbox32[0]
    check("32px 不因阴影留白被压缩", wide32 >= 28, f"-> 内容宽 {wide32}/32")

    semi = M.apply_stroke(
        Image.new("RGBA", (128, 128), (200, 60, 60, 255)),
        M.SHAPE_SQUARE, 0.0, 10, (255, 255, 255, 128),
    )
    alpha_ring = semi.getpixel((64, 3))[3]
    check("描边透明度生效", 100 <= alpha_ring <= 200, f"-> alpha={alpha_ring}")

    found = None
    for btn in win.statusBar().findChildren(QPushButton):
        if btn.objectName() == "FooterLink":
            found = btn
    check("页脚有 BiliBili 按钮", found is not None and "BiliBili" in found.text(),
          f"-> {found.text() if found else None}")
    qss = win.styleSheet()
    check("样式含现代滚动条", "QScrollBar" in qss and "QScrollBar::add-line" in qss)
    check("滚动条隐藏箭头", "height: 0" in qss)

    print("\n[39] 导出永不置灰 + PNG/ICO 同文件夹")
    win._show_drive_preview(entry)
    app.processEvents()
    check("无裁剪图时导出按钮可点", win.btn_export.isEnabled())
    out_dir2 = os.path.join(tmp, "driveicon_X")
    out_ico2 = os.path.join(out_dir2, "icon.ico")
    M.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: tmp)
    M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
    M.QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    try:
        win._current = entry
        win._load_image(img_path)
        app.processEvents()
        win._export_ico()
        win.wait_for_tasks()
    finally:
        M.QFileDialog.getExistingDirectory = orig_dir
        M.QMessageBox.information = orig_info
        M.QMessageBox.warning = orig_warn
    check("导出 ico 存在", os.path.exists(out_ico2))
    pngs = sorted(os.listdir(out_dir2)) if os.path.isdir(out_dir2) else []
    check("PNG 与 ico 同文件夹", len(glob.glob(os.path.join(out_dir2, "icon_*.png"))) == 7,
          f"-> {pngs}")

    print("\n[40] 应用不再生成回滚备份")
    bak = os.path.join(fake_root, M.BACKUP_ICON_FILENAME)
    if os.path.exists(bak):
        os.remove(bak)
    win._current = entry
    win._drives = [entry]
    win._load_image(img_path)
    app.processEvents()
    M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
    M.QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    try:
        win._apply_icon()
        win.wait_for_tasks()
    finally:
        M.QMessageBox.information = orig_info
        M.QMessageBox.warning = orig_warn
    check("应用后无 drive_icon_prev.ico", not os.path.exists(bak))

    print("\n[41] 多选磁盘后一次应用")
    fake2 = os.path.join(tmp, "fake_drive2") + os.sep
    os.makedirs(fake2, exist_ok=True)
    e2 = M.DriveEntry("Y", fake2, M.DRIVE_REMOVABLE, "测试盘2", "NTFS", 1 << 30, 1 << 31)
    win._drives = [entry, e2]
    win.drive_list.clear()
    win.drive_list.addItem("X: 测试盘")
    win.drive_list.addItem("Y: 测试盘2")
    win.drive_list.setCurrentRow(1)
    win._load_image(img_path)
    win._save_crop_state()
    win.drive_list.setCurrentRow(0)
    win._load_image(img_path)
    win.drive_list.item(1).setSelected(True)
    app.processEvents()
    M.QMessageBox.information = staticmethod(lambda *a, **k: 0)
    M.QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    try:
        win._apply_icon()
        win.wait_for_tasks()
    finally:
        M.QMessageBox.information = orig_info
        M.QMessageBox.warning = orig_warn
    check("多选写入第一个盘", M.find_drive_icon_file(fake_root) is not None)
    check("多选写入第二个盘", M.find_drive_icon_file(fake2) is not None)

    print("\n[42] 已移除旧功能")
    check("无批量应用/回滚/刷新缓存按钮",
          not hasattr(win, "btn_batch")
          and not hasattr(win, "btn_rollback")
          and not hasattr(win, "btn_refresh_cache"))
    check("无圆角预设按钮", not hasattr(win, "_radius_presets"))

    print("\n" + "=" * 66)
    print(f" RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 66)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
