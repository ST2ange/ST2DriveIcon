# -*- coding: utf-8 -*-
"""Win32 / Shell / 磁盘状态 / autorun / 注册表。"""
import ctypes
import glob
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
from typing import List, Optional, Tuple
from .qt_compat import QFileIconProvider, QFileInfo, QIcon, QPixmap
from .constants import *
from .models import DriveEntry

# ---------------------------------------------------------------- Win32 封装

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32", use_last_error=True)

WM_DROPFILES = 0x0233
WM_COPYDATA = 0x004A
WM_COPYGLOBALDATA = 0x0049
MSGFLT_ALLOW = 1

# 显式声明 Win32 签名，避免 64 位下默认 c_int 的截断/可变参数误判。
kernel32.GetLogicalDriveStringsW.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
kernel32.GetLogicalDriveStringsW.restype = wintypes.DWORD
kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
kernel32.GetDriveTypeW.restype = wintypes.UINT
kernel32.GetVolumeInformationW.argtypes = [
    wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
    wintypes.LPDWORD, wintypes.LPDWORD, wintypes.LPDWORD,
    wintypes.LPWSTR, wintypes.DWORD,
]
kernel32.GetVolumeInformationW.restype = wintypes.BOOL
kernel32.GetDiskFreeSpaceExW.argtypes = [
    wintypes.LPCWSTR,
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
    ctypes.POINTER(ctypes.c_ulonglong),
]
kernel32.GetDiskFreeSpaceExW.restype = wintypes.BOOL
kernel32.SetFileAttributesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
kernel32.SetFileAttributesW.restype = wintypes.BOOL
kernel32.SetVolumeLabelW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
kernel32.SetVolumeLabelW.restype = wintypes.BOOL

shell32.IsUserAnAdmin.argtypes = []
shell32.IsUserAnAdmin.restype = wintypes.BOOL
shell32.ShellExecuteW.argtypes = [
    wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
    wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int,
]
shell32.ShellExecuteW.restype = wintypes.HINSTANCE
shell32.SHChangeNotify.argtypes = [
    wintypes.LONG, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p,
]
shell32.SHChangeNotify.restype = None

# DWM 标题栏主题接管：Windows 11 才会生效，旧系统安全忽略。
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_LEGACY = 19
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

try:
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    dwmapi.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
    ]
    dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
except Exception:
    dwmapi = None

# UIPI（管理员模式）文件拖放：撤销 Qt 的 OLE DropTarget，改用 WM_DROPFILES。
ole32.RevokeDragDrop.argtypes = [wintypes.HWND]
ole32.RevokeDragDrop.restype = ctypes.c_long
shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
shell32.DragAcceptFiles.restype = None
shell32.DragQueryFileW.argtypes = [
    wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT,
]
shell32.DragQueryFileW.restype = wintypes.UINT
shell32.DragQueryPoint.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(wintypes.POINT),
]
shell32.DragQueryPoint.restype = wintypes.BOOL
shell32.DragFinish.argtypes = [wintypes.HANDLE]
shell32.DragFinish.restype = None
user32.ChangeWindowMessageFilterEx.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.DWORD, ctypes.c_void_p,
]
user32.ChangeWindowMessageFilterEx.restype = wintypes.BOOL


def colorref(hex_color: str) -> int:
    """#RRGGBB → Win32 COLORREF（0x00BBGGRR）。R/B 必须交换。"""
    text = (hex_color or "").strip().lstrip("#")
    if len(text) == 8:          # #AARRGGBB → 丢掉 alpha
        text = text[2:]
    if len(text) != 6:
        return 0
    try:
        r = int(text[0:2], 16)
        g = int(text[2:4], 16)
        b = int(text[4:6], 16)
    except ValueError:
        return 0
    return (b << 16) | (g << 8) | r


def apply_titlebar_theme(hwnd: int, dark: bool,
                         caption_hex: str, text_hex: str,
                         border_hex: str = "") -> bool:
    """让 Windows 标题栏跟随软件主题（含激活/失焦状态）。"""
    if not hwnd or dwmapi is None:
        return False
    hwnd_val = wintypes.HWND(int(hwnd))
    ok = True

    def _set(attribute: int, value: int) -> bool:
        try:
            data = ctypes.c_int(int(value))
            result = dwmapi.DwmSetWindowAttribute(
                hwnd_val, attribute, ctypes.byref(data), ctypes.sizeof(data)
            )
            return result == 0
        except Exception:
            return False

    if not _set(DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if dark else 0):
        _set(DWMWA_USE_IMMERSIVE_DARK_MODE_LEGACY, 1 if dark else 0)
    caption = colorref(caption_hex)
    text = colorref(text_hex)
    border = colorref(border_hex) if border_hex else 0
    if not _set(DWMWA_CAPTION_COLOR, caption):
        ok = False
    if not _set(DWMWA_TEXT_COLOR, text):
        ok = False
    if border_hex:
        _set(DWMWA_BORDER_COLOR, border)
    return ok


def is_admin() -> bool:
    """当前进程是否具备管理员权限。"""
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def enable_uipi_file_drop(hwnd: int) -> bool:
    """管理员模式下启用 WM_DROPFILES，绕过 UIPI 对 Qt OLE DropTarget 的拦截。"""
    if not hwnd:
        return False
    ok = True
    try:
        ole32.RevokeDragDrop(wintypes.HWND(hwnd))
    except Exception:
        # 没有 OLE DropTarget 时会返回错误；不应阻止 WM_DROPFILES 兜底。
        pass
    try:
        shell32.DragAcceptFiles(wintypes.HWND(hwnd), True)
    except Exception:
        ok = False
    for message in (WM_DROPFILES, WM_COPYDATA, WM_COPYGLOBALDATA):
        try:
            user32.ChangeWindowMessageFilterEx(
                wintypes.HWND(hwnd), message, MSGFLT_ALLOW, None
            )
        except Exception:
            ok = False
    return ok


def drag_query_file(hdrop: int, index: int = 0) -> str:
    """读取 WM_DROPFILES 中第 index 个文件路径。"""
    try:
        length = int(shell32.DragQueryFileW(wintypes.HANDLE(hdrop), index, None, 0))
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        shell32.DragQueryFileW(
            wintypes.HANDLE(hdrop), index, buffer, length + 1
        )
        return buffer.value
    except Exception:
        return ""


def drag_query_point(hdrop: int) -> Tuple[int, int]:
    """读取 WM_DROPFILES 的客户区释放点。"""
    try:
        point = wintypes.POINT()
        if shell32.DragQueryPoint(wintypes.HANDLE(hdrop), ctypes.byref(point)):
            return int(point.x), int(point.y)
    except Exception:
        pass
    return 0, 0


def drag_finish(hdrop: int) -> None:
    """释放 WM_DROPFILES 句柄，必须在处理结束时调用。"""
    try:
        shell32.DragFinish(wintypes.HANDLE(hdrop))
    except Exception:
        pass


def relaunch_as_admin() -> bool:
    """以管理员身份重启当前程序。返回是否成功发起。"""
    try:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = subprocess.list2cmdline(sys.argv[1:])
        else:
            exe = sys.executable
            script = os.path.abspath(sys.argv[0])
            params = subprocess.list2cmdline([script] + sys.argv[1:])
        rc = shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        return int(rc or 0) > 32
    except Exception:
        return False


def get_logical_drives() -> List[str]:
    """枚举所有逻辑盘符，形如 ['C:', 'D:', ...]。"""
    buf_len = kernel32.GetLogicalDriveStringsW(0, None)
    if buf_len <= 0:
        return []
    buf = ctypes.create_unicode_buffer(buf_len)
    kernel32.GetLogicalDriveStringsW(buf_len, buf)
    raw = buf[:]
    return [p.strip("\x00") for p in raw.split("\x00") if p.strip("\x00")]


def get_drive_type(root: str) -> int:
    try:
        return int(kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)))
    except Exception:
        return 0


def get_volume_info(root: str) -> Tuple[str, str, str]:
    """返回 (卷标, 文件系统, 序列号)。"""
    label = ctypes.create_unicode_buffer(261)
    fs = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD(0)
    maxlen = wintypes.DWORD(0)
    flags = wintypes.DWORD(0)
    ok = kernel32.GetVolumeInformationW(
        ctypes.c_wchar_p(root), label, 261, ctypes.byref(serial),
        ctypes.byref(maxlen), ctypes.byref(flags), fs, 261,
    )
    if not ok:
        return "", "", ""
    return label.value, fs.value, f"{serial.value:08X}"


def get_volume_flags(root: str) -> int:
    """返回卷文件系统标志；无法读取时返回 0。"""
    label = ctypes.create_unicode_buffer(261)
    fs = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD(0)
    maxlen = wintypes.DWORD(0)
    flags = wintypes.DWORD(0)
    ok = kernel32.GetVolumeInformationW(
        ctypes.c_wchar_p(root), label, 261, ctypes.byref(serial),
        ctypes.byref(maxlen), ctypes.byref(flags), fs, 261,
    )
    return int(flags.value) if ok else 0


def is_volume_readonly(root: str) -> bool:
    return bool(get_volume_flags(root) & FILE_READ_ONLY_VOLUME)


def get_disk_space(root: str) -> Tuple[int, int]:
    """返回 (可用字节, 总字节)。"""
    free = ctypes.c_ulonglong(0)
    total = ctypes.c_ulonglong(0)
    total_free = ctypes.c_ulonglong(0)
    ok = kernel32.GetDiskFreeSpaceExW(
        ctypes.c_wchar_p(root), ctypes.byref(free),
        ctypes.byref(total), ctypes.byref(total_free),
    )
    if not ok:
        return 0, 0
    return free.value, total.value


def set_file_attributes(path: str, attrs: int) -> bool:
    try:
        return bool(kernel32.SetFileAttributesW(ctypes.c_wchar_p(path), attrs))
    except Exception:
        return False


def clear_file_attributes(path: str) -> bool:
    """清除隐藏/系统/只读属性，便于覆盖或删除。"""
    if not os.path.exists(path):
        return True
    return set_file_attributes(path, FILE_ATTRIBUTE_NORMAL | FILE_ATTRIBUTE_ARCHIVE)


def set_hidden_system(path: str) -> bool:
    return set_file_attributes(
        path, FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM | FILE_ATTRIBUTE_ARCHIVE
    )


def shell_change_notify(event: int, flags: int, item: Optional[str] = None) -> None:
    try:
        if item is not None and flags == SHCNF_PATHW:
            shell32.SHChangeNotify(
                event, flags, ctypes.c_wchar_p(item), None
            )
        else:
            shell32.SHChangeNotify(event, flags, None, None)
    except Exception:
        pass


def run_ie4uinit(timeout: int = 8) -> bool:
    """重建 Windows 图标缓存；返回是否成功执行。"""
    ie4uinit = os.path.join(os.environ.get("WINDIR", r"C:\Windows"),
                            "System32", "ie4uinit.exe")
    if not os.path.exists(ie4uinit):
        return False
    try:
        result = subprocess.run(
            [ie4uinit, "-show"], timeout=timeout,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.returncode == 0
    except Exception:
        return False


def refresh_shell(letter: str, rebuild_cache: bool = True) -> bool:
    """多连刷新：全局关联 + 介质插入 + 目录 + 单盘 + 重建图标缓存。"""
    shell_change_notify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST)
    has_letter = bool(letter) and len(letter) >= 1
    if has_letter:
        shell_change_notify(SHCNE_MEDIAINSERTED, SHCNF_PATHW, f"{letter}:\\")
        shell_change_notify(SHCNE_UPDATEDIR, SHCNF_PATHW, f"{letter}:\\")
        shell_change_notify(SHCNE_UPDATEITEM, SHCNF_PATHW, f"{letter}:\\")

    ok = run_ie4uinit() if rebuild_cache else True

    if has_letter:
        shell_change_notify(SHCNE_UPDATEITEM, SHCNF_PATHW, f"{letter}:\\")
    return ok


INVALID_LABEL_CHARS = set('\\/:*?"<>|')


def validate_label(label: str, fs: str) -> Optional[str]:
    """校验卷标合法性，通过返回 None，否则返回中文错误说明。"""
    if label == "":
        return None                      # 允许清空卷标
    if len(label) > 32:
        return "名称最长 32 个字符。"
    for ch in label:
        if ch in INVALID_LABEL_CHARS:
            return f'名称不能包含字符 {ch}'
        if ord(ch) < 32 or ord(ch) == 127 or ch in "\u2028\u2029":
            return "名称不能包含换行或控制字符。"
    upper_fs = (fs or "").upper()
    if upper_fs.startswith("FAT") or upper_fs == "EXFAT":
        if len(label) > 11:
            return "该文件系统（FAT / exFAT）的卷标最多 11 个字符。"
    return None


def safe_autorun_label(label: str) -> str:
    """写 autorun.inf 前再次清洗，防止换行/控制字符注入额外键值。"""
    return "".join(
        ch for ch in (label or "")
        if ord(ch) >= 32 and ord(ch) != 127 and ch not in "\r\n\u2028\u2029"
    )


def set_volume_label(root: str, label: str) -> None:
    """修改卷标。卷标写在卷自身的引导区/根目录，换电脑依然有效。"""
    ok = kernel32.SetVolumeLabelW(ctypes.c_wchar_p(root), ctypes.c_wchar_p(label))
    if not ok:
        err = ctypes.get_last_error()
        msg = ctypes.FormatError(err).strip() if err else "SetVolumeLabelW 调用失败"
        raise OSError(err, msg)


def update_autorun_label(root: str, label: str) -> bool:
    """若盘上有本工具生成的 autorun.inf，同步其中的 Label= 行，避免名字被旧配置覆盖。"""
    inf = os.path.join(root, AUTORUN_FILENAME)
    if not os.path.exists(inf):
        return False
    try:
        with open(inf, "r", encoding="utf-16", errors="ignore") as f:
            content = f.read()
    except Exception:
        return False
    if AUTORUN_MARKER not in content:
        return False
    lines = [ln for ln in content.splitlines() if not ln.strip().lower().startswith("label=")]
    clean = safe_autorun_label(label)
    if clean:
        lines.append(f"Label={clean}")
    try:
        clear_file_attributes(inf)
        with open(inf, "w", encoding="utf-16", newline="") as f:
            f.write("\r\n".join(lines) + "\r\n")
        set_hidden_system(inf)
        return True
    except OSError:
        return False


def human_size(num: int) -> str:
    step = 1024.0
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < step:
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= step
    return f"{num:.1f} PB"


def scan_drives() -> List[DriveEntry]:
    entries: List[DriveEntry] = []
    for root in get_logical_drives():
        if len(root) < 2 or root[1] != ":":
            continue
        dt = get_drive_type(root)
        if dt in (0, DRIVE_CDROM, DRIVE_REMOTE):
            continue
        letter = root[0].upper()
        full = f"{letter}:\\"
        if dt == DRIVE_REMOVABLE:
            # 无介质的读卡器会返回 0 容量，跳过
            if not os.path.exists(full):
                continue
        label, fs, serial = get_volume_info(full)
        free, total = get_disk_space(full)
        if total <= 0 and dt == DRIVE_REMOVABLE:
            continue
        entries.append(DriveEntry(letter, full, dt, label, fs, free, total, serial))
    entries.sort(key=lambda e: (0 if e.is_removable else 1, e.letter))
    return entries


def _autorun_icon_name(content: str) -> str:
    """从 autorun.inf 文本解析 Icon= 指向的文件名（去掉索引与引号）。"""
    match = re.search(r"(?im)^\s*icon\s*=\s*(.+)$", content or "")
    if not match:
        return ""
    raw = match.group(1).strip().strip('"').strip("'")
    if "," in raw:
        raw = raw.split(",", 1)[0]
    return raw.strip().strip('"').strip("'")


def find_drive_icon_file(root: str) -> Optional[str]:
    """定位盘上当前生效的自定义图标文件。

    优先级：autorun.inf 的 Icon= 指向 → drive_icon_<hash8>.ico（最新优先）
    → drive_icon.ico → .drive_icon.ico。
    """
    if not root:
        return None
    base = root if root.endswith(os.sep) or root.endswith("/") else root + os.sep
    content = _read_autorun_text("", base)
    declared = _autorun_icon_name(content)
    if declared and not os.path.isabs(declared):
        candidate = os.path.normpath(os.path.join(base, declared))
        try:
            inside = os.path.commonpath(
                [os.path.abspath(candidate), os.path.abspath(base)]
            ) == os.path.abspath(base)
        except ValueError:
            inside = False
        if inside and os.path.isfile(candidate):
            return candidate

    try:
        hashed = sorted(
            (
                path for path in glob.glob(os.path.join(base, "drive_icon_*.ico"))
                if ICON_HASH_RE.match(os.path.basename(path))
            ),
            key=os.path.getmtime,
            reverse=True,
        )
    except OSError:
        hashed = []
    for path in hashed:
        if os.path.isfile(path):
            return path

    for name in (ICON_FILENAME, LEGACY_ICON_FILENAME):
        candidate = os.path.join(base, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def load_drive_icon(entry: "DriveEntry") -> QPixmap:
    """取磁盘当前图标：优先用盘上已有的自定义 ico，其次读取系统 shell 图标。

    注意：QPixmap(path) 读取 .ico 只会拿第一层（通常是 16×16），
    必须用 QIcon.pixmap(256) 才会挑选最大的那一层，否则放大后极糊。
    """
    path = find_drive_icon_file(entry.root)
    if path:
        icon = QIcon(path)
        if not icon.isNull():
            pm = icon.pixmap(256, 256)
            if not pm.isNull():
                return pm
    try:
        provider = QFileIconProvider()
        icon = provider.icon(QFileInfo(entry.root))
        if not icon.isNull():
            pm = icon.pixmap(256, 256)
            if not pm.isNull():
                return pm
    except Exception:
        pass
    return QPixmap()


def _read_autorun_text(letter: str, root: Optional[str] = None) -> str:
    """读取目标盘 autorun.inf 文本，兼容 UTF-16（含无 BOM）、UTF-8、GBK。"""
    base = root or f"{letter}:\\"
    inf = os.path.join(base, AUTORUN_FILENAME)
    if not os.path.exists(inf):
        return ""
    try:
        with open(inf, "rb") as f:
            data = f.read()
    except OSError:
        return ""

    encodings: List[str] = []
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        encodings = ["utf-16"]
    elif data[:3] == b"\xef\xbb\xbf":
        encodings = ["utf-8-sig"]
    elif b"\x00" in data[:512]:
        # 无 BOM 的 UTF-16：根据 NUL 落在奇/偶位置判断端序
        chunk = data[:512]
        even_nul = sum(1 for i in range(0, len(chunk), 2) if chunk[i] == 0)
        odd_nul = sum(1 for i in range(1, len(chunk), 2) if chunk[i] == 0)
        encodings = ["utf-16-be" if even_nul > odd_nul else "utf-16-le"]
    encodings += ["utf-8", "gbk", "latin1"]

    for enc in encodings:
        try:
            text = data.decode(enc).lstrip("\ufeff")
        except Exception:
            continue
        if text.strip():
            return text
    return data.decode("utf-8", errors="ignore")


def registry_icon_path(letter: str) -> Optional[str]:
    """读取 HKLM DriveIcons\\<盘符>\\DefaultIcon 的默认值；目标文件不存在时返回 None。"""
    import winreg

    key_path = f"{DRIVEICONS_REG_PATH}\\{letter.upper()}\\DefaultIcon"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_READ) as key:
            value, _type = winreg.QueryValueEx(key, "")
            value = str(value)
    except FileNotFoundError:
        return None
    except OSError:
        return None
    target = value.rsplit(",", 1)[0].strip().strip('"')
    if target and not os.path.exists(os.path.expandvars(target)):
        return None
    return value


def custom_icon_status(letter: str, root: Optional[str] = None) -> dict:
    """综合检测盘符的自定义图标配置来源。root 可覆盖实际路径，便于测试与非常规挂载。"""
    base = root or f"{letter}:\\"
    content = _read_autorun_text(letter, base)
    return {
        "icon_file": find_drive_icon_file(base) is not None,
        "our_autorun": AUTORUN_MARKER in content,
        "autorun_icon": re.search(r"(?im)^\s*icon\s*=", content) is not None,
        "registry": registry_icon_path(letter),
    }


def drive_has_custom_icon(letter: str, root: Optional[str] = None) -> bool:
    st = custom_icon_status(letter, root)
    return bool(st["our_autorun"] or st["autorun_icon"] or st["registry"])


def describe_icon_status_from(st: dict) -> str:
    """把已有检测结果转成一句人类能读的状态描述。"""
    parts = []
    if st["our_autorun"]:
        parts.append("autorun")
    elif st["autorun_icon"]:
        parts.append("autorun（第三方）")
    if st["registry"]:
        parts.append("注册表")
    if parts:
        return "自定义 · " + "+".join(parts)
    if st["icon_file"]:
        return "图标未生效"
    return "默认图标"


def describe_icon_status(letter: str, root: Optional[str] = None) -> str:
    """把检测结果转成一句人类能读的状态描述（刻意精简，避免在左栏折行）。"""
    return describe_icon_status_from(custom_icon_status(letter, root))
