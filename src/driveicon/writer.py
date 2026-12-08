# -*- coding: utf-8 -*-
"""磁盘写入/恢复/导出业务服务：两阶段事务 + 文件级 Undo Log。

本模块不依赖 QWidget、QPixmap、QMessageBox，可安全运行在 worker 线程。
"""
from __future__ import annotations

import glob
import hashlib
import os
import shutil
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from PIL import Image

from .constants import (
    AUTORUN_FILENAME, AUTORUN_MARKER, BACKUP_ICON_FILENAME,
    DRIVE_FIXED, ICON_FILE_PREFIX, ICON_FILENAME, ICON_HASH_RE,
    LEGACY_ICON_FILENAME,
)
from .imaging import render_cropped_pil, save_multi_size_ico
from .models import DriveEntry, NormalizedCrop, RenderStyle
from . import win32_api as win32


RegistryWriter = Callable[[str, str], None]
RegistryDeleter = Callable[[str], None]
ShellRefresher = Callable[..., bool]


@dataclass
class WriteInfo:
    ico_path: str
    inf_path: str
    reg_msg: str = ""
    backup_note: str = ""
    third_party_backup: str = ""
    icon_name: str = ""
    hash8: str = ""
    removed_old: List[str] = field(default_factory=list)

    def __getitem__(self, key: str):
        return getattr(self, key)

    def get(self, key: str, default=None):
        return getattr(self, key, default)


class IconWriter:
    def __init__(self):
        self.last_undo_log: dict = {}

    # ---- 可替换的原子替换/文件操作，供事务失败测试注入 ----
    def _replace_file(self, src: str, dst: str) -> None:
        os.replace(src, dst)

    @staticmethod
    def _clear_attrs(path: str) -> None:
        win32.clear_file_attributes(path)

    @staticmethod
    def _hide(path: str) -> None:
        win32.set_hidden_system(path)

    @staticmethod
    def _is_hidden(path: str) -> bool:
        try:
            return bool(getattr(os.stat(path), "st_file_attributes", 0) & 0x02)
        except OSError:
            return False

    def _write_registry_default(self, letter: str, ico_path: str) -> None:
        import winreg

        key_path = f"{win32.DRIVEICONS_REG_PATH}\\{letter.upper()}\\DefaultIcon"
        with winreg.CreateKeyEx(
            winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_WRITE
        ) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f"{ico_path},0")

    def _delete_registry_default(self, letter: str) -> None:
        import winreg

        path = f"{win32.DRIVEICONS_REG_PATH}\\{letter.upper()}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0,
                                winreg.KEY_ALL_ACCESS) as key:
                try:
                    winreg.DeleteKey(key, "DefaultIcon")
                except FileNotFoundError:
                    pass
        except FileNotFoundError:
            return
        try:
            winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, path)
        except OSError:
            pass

    @staticmethod
    def _read_registry_state(letter: str) -> Optional[Tuple[str, int]]:
        import winreg

        path = f"{win32.DRIVEICONS_REG_PATH}\\{letter.upper()}\\DefaultIcon"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0,
                                winreg.KEY_READ) as key:
                value, typ = winreg.QueryValueEx(key, "")
                return str(value), int(typ)
        except OSError:
            return None

    @staticmethod
    def _restore_registry_state(letter: str, state: Optional[Tuple[str, int]]) -> None:
        import winreg

        path = f"{win32.DRIVEICONS_REG_PATH}\\{letter.upper()}\\DefaultIcon"
        try:
            if state is None:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                    f"{win32.DRIVEICONS_REG_PATH}\\{letter.upper()}",
                                    0, winreg.KEY_ALL_ACCESS) as key:
                    try:
                        winreg.DeleteKey(key, "DefaultIcon")
                    except FileNotFoundError:
                        pass
            else:
                with winreg.CreateKeyEx(
                    winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_WRITE
                ) as key:
                    winreg.SetValueEx(key, "", 0, state[1], state[0])
        except OSError:
            pass

    def write_drive(
        self,
        entry: DriveEntry,
        base_pil: Image.Image,
        style: RenderStyle,
        write_registry: bool = True,
        registry_writer: Optional[RegistryWriter] = None,
        refresh_shell: Optional[ShellRefresher] = None,
        refresh: bool = True,
    ) -> WriteInfo:
        """两阶段写入：staging 后提交；失败按 undo_log 逆序恢复文件。

        目标文件名按盘类型区分：
        - 可移动盘用内容指纹 drive_icon_<hash8>.ico，换电脑不会命中旧缓存；
        - 本地固定盘用稳定的 drive_icon.ico。部分 Windows 版本（如 Win11 24H2）
          对本地盘的新文件名会缓存一次解析失败，之后即使文件正确也不重读，
          稳定文件名可以规避这个 shell 缺陷。
        """
        root = entry.root
        inf_path = os.path.join(root, AUTORUN_FILENAME)
        use_hash_name = entry.drive_type != DRIVE_FIXED
        pid = os.getpid()
        staged_ico = os.path.join(root, f"drive_icon_stage.{pid}.tmp")
        tmp_inf = f"{inf_path}.{pid}.tmp"
        third_backup = ""

        self.last_undo_log = {}
        undo: Dict[str, object] = {
            "ico_path": "",
            "ico_existed": False,
            "inf_existed": os.path.exists(inf_path),
            "ico_bak": "",
            "inf_bak": f"{inf_path}.{pid}.txn_bak",
            "ico_hidden": False,
            "inf_hidden": self._is_hidden(inf_path),
            "third_party_backup": "",
            "ico_committed": False,
            "inf_committed": False,
            "registry_written": False,
        }
        self.last_undo_log = undo
        reg_before = None
        if write_registry and entry.drive_type == DRIVE_FIXED:
            reg_before = self._read_registry_state(entry.letter)
        undo["registry_before"] = reg_before

        # ---------- 阶段 1：pre-flight + staging ----------
        if not os.path.exists(root):
            raise OSError(f"{entry.letter}: 磁盘不可用")
        if not os.access(root, os.W_OK):
            raise PermissionError(f"{entry.letter}: 处于只读或写保护状态")
        if win32.is_volume_readonly(root):
            raise PermissionError(f"{entry.letter}: 该卷标记为只读（FILE_READ_ONLY_VOLUME）")
        if entry.serial:
            _label, _fs, current_serial = win32.get_volume_info(root)
            if current_serial and current_serial != entry.serial:
                raise OSError(f"{entry.letter}: 磁盘已更换，请刷新盘符后重试")

        try:
            for p in (staged_ico, tmp_inf, str(undo["inf_bak"])):
                self._clear_attrs(p)
                try:
                    os.remove(p)
                except OSError:
                    pass

            # 第三方 autorun 持久备份（恢复默认时可还原）
            if os.path.exists(inf_path):
                existing = win32._read_autorun_text(entry.letter, root)
                if AUTORUN_MARKER not in existing and existing.strip():
                    third_backup = os.path.join(
                        root, f"autorun_backup_{time.strftime('%Y%m%d_%H%M%S')}.inf"
                    )
                    try:
                        shutil.copy2(inf_path, third_backup)
                        undo["third_party_backup"] = third_backup
                    except OSError:
                        third_backup = ""

            save_multi_size_ico(
                base_pil, staged_ico, style.shape, style.radius_percent,
                style.stroke_px, style.stroke_color, style.shadow,
            )
            with open(staged_ico, "rb") as f:
                hash8 = hashlib.sha256(f.read()).hexdigest()[:8]
            if use_hash_name:
                target_name = f"{ICON_FILE_PREFIX}{hash8}.ico"
            else:
                target_name = ICON_FILENAME
            ico_path = os.path.join(root, target_name)
            ico_bak = f"{ico_path}.{pid}.txn_bak"
            undo.update({
                "ico_path": ico_path,
                "ico_bak": ico_bak,
                "ico_existed": os.path.exists(ico_path),
                "ico_hidden": self._is_hidden(ico_path),
            })

            if os.path.exists(inf_path):
                shutil.copy2(inf_path, str(undo["inf_bak"]))
                self._clear_attrs(str(undo["inf_bak"]))
            if os.path.exists(ico_path):
                shutil.copy2(ico_path, ico_bak)
                self._clear_attrs(ico_bak)

            label = win32.safe_autorun_label((entry.label or "").strip())
            content = f"{AUTORUN_MARKER}\r\n[Autorun]\r\nIcon={target_name},0\r\n"
            if label:
                content += f"Label={label}\r\n"
            with open(tmp_inf, "w", encoding="utf-16", newline="") as f:
                f.write(content)
            self._hide(staged_ico)
            self._hide(tmp_inf)

            # ---------- 阶段 2：commit ----------
            # 先置位再替换：替换钩子若在落盘后抛错，也能按已提交状态回滚。
            # 属性按目标单独清理，避免 ico 替换失败时提前丢掉 inf 的隐藏/系统属性。
            self._clear_attrs(ico_path)
            undo["ico_committed"] = True
            self._replace_file(staged_ico, ico_path)
            self._clear_attrs(inf_path)
            undo["inf_committed"] = True
            self._replace_file(tmp_inf, inf_path)

            reg_msg = ""
            if write_registry:
                if entry.drive_type == DRIVE_FIXED:
                    try:
                        (registry_writer or self._write_registry_default)(
                            entry.letter, ico_path
                        )
                        undo["registry_written"] = True
                        reg_msg = f"已写入 HKLM\\{win32.DRIVEICONS_REG_PATH}\\{entry.letter}\\DefaultIcon"
                    except PermissionError:
                        reg_msg = "未写入（需要管理员权限）"
                    except Exception as exc:
                        reg_msg = f"写入失败：{exc}"
                else:
                    reg_msg = "已跳过（可移动盘仅用 autorun）"
            else:
                reg_msg = "已跳过（未勾选）"

            # 提交全部成功后才清理旧图标，避免中途失败破坏盘上原配置。
            self._hide(ico_path)
            self._hide(inf_path)
            removed_old = self._remove_stale_icons(root, ico_path)
            backup_note = (
                f"\n原有 autorun.inf 已备份为：{os.path.basename(third_backup)}"
                if third_backup else ""
            )
            if refresh and refresh_shell is not None:
                try:
                    refresh_shell(entry.letter)
                except Exception:
                    pass
            info = WriteInfo(
                ico_path=ico_path,
                inf_path=inf_path,
                reg_msg=reg_msg,
                backup_note=backup_note,
                third_party_backup=third_backup,
            )
            info.icon_name = target_name
            info.hash8 = hash8
            info.removed_old = removed_old
            return info
        except Exception:
            self._undo(entry, undo)
            raise
        finally:
            for p in (staged_ico, tmp_inf, str(undo.get("ico_bak") or ""),
                      str(undo.get("inf_bak") or "")):
                if not p:
                    continue
                self._clear_attrs(p)
                try:
                    os.remove(p)
                except OSError:
                    pass

    @staticmethod
    def _stale_icon_files(root: str, keep: str) -> List[str]:
        """列出所有需要清理的旧自定义图标（含旧版命名与历史指纹）。"""
        keep_abs = os.path.abspath(keep) if keep else ""
        candidates: List[str] = []
        for pattern in ("drive_icon_*.ico", "drive_icon.ico", ".drive_icon.ico",
                        BACKUP_ICON_FILENAME):
            candidates.extend(glob.glob(os.path.join(root, pattern)))
        result = []
        for path in candidates:
            if not os.path.isfile(path):
                continue
            name = os.path.basename(path)
            is_known = (
                ICON_HASH_RE.match(name) is not None
                or name in (ICON_FILENAME, LEGACY_ICON_FILENAME,
                            BACKUP_ICON_FILENAME)
            )
            if not is_known:
                continue
            if keep_abs and os.path.abspath(path) == keep_abs:
                continue
            result.append(path)
        return result

    def _remove_stale_icons(self, root: str, keep: str) -> List[str]:
        removed: List[str] = []
        for path in self._stale_icon_files(root, keep):
            self._clear_attrs(path)
            try:
                os.remove(path)
                removed.append(os.path.basename(path))
            except OSError:
                pass
        return removed

    def _undo(self, entry: DriveEntry, undo: dict) -> None:
        root = entry.root
        ico_path = str(undo.get("ico_path") or "")
        inf_path = os.path.join(root, AUTORUN_FILENAME)

        def restore(dst: str, existed: bool, bak: str, was_hidden: bool) -> None:
            self._clear_attrs(dst)
            if existed and os.path.exists(bak):
                try:
                    shutil.copy2(bak, dst)
                except OSError:
                    pass
            else:
                try:
                    os.remove(dst)
                except OSError:
                    pass
            if was_hidden and os.path.exists(dst):
                self._hide(dst)

        # 逆序补偿：注册表 → autorun.inf → 本次目标 ico
        if undo.get("registry_written"):
            try:
                self._restore_registry_state(entry.letter, undo.get("registry_before"))
            except Exception:
                pass
        if undo.get("inf_committed"):
            restore(inf_path, bool(undo.get("inf_existed")),
                    str(undo.get("inf_bak")), bool(undo.get("inf_hidden")))
        elif undo.get("inf_existed") and undo.get("inf_hidden") \
                and os.path.exists(inf_path):
            # ico 替换失败时 inf 还没被动过，但要保证原有隐藏+系统属性仍在。
            self._hide(inf_path)
        if ico_path and undo.get("ico_committed"):
            # 新指纹文件原不存在 → 删除；同指纹已存在 → 从备份还原。
            restore(ico_path, bool(undo.get("ico_existed")),
                    str(undo.get("ico_bak")), bool(undo.get("ico_hidden")))
        third = str(undo.get("third_party_backup") or "")
        if third and os.path.exists(third):
            self._clear_attrs(third)
            try:
                os.remove(third)
            except OSError:
                pass

    def restore_drive(
        self,
        entry: DriveEntry,
        delete_registry: Optional[RegistryDeleter] = None,
        refresh_shell: Optional[ShellRefresher] = None,
        refresh: bool = True,
    ) -> dict:
        """恢复默认图标；只删除自家 autorun，并尽量还原第三方备份。"""
        root = entry.root
        if not os.path.exists(root):
            raise OSError(f"{entry.letter}: 无法访问")
        if win32.is_volume_readonly(root):
            raise PermissionError(f"{entry.letter}: 该卷标记为只读")
        ico_path = os.path.join(root, ICON_FILENAME)
        inf_path = os.path.join(root, AUTORUN_FILENAME)
        removed: List[str] = []
        restored_note = ""
        reg_denied = False

        backups = sorted(
            glob.glob(os.path.join(root, "autorun_backup_*.inf")),
            key=lambda p: os.path.getmtime(p), reverse=True,
        )
        if os.path.exists(inf_path):
            content = win32._read_autorun_text(entry.letter, root)
            if AUTORUN_MARKER in content:
                self._clear_attrs(inf_path)
                os.remove(inf_path)
                removed.append(AUTORUN_FILENAME)
                if backups:
                    try:
                        self._clear_attrs(backups[0])
                        shutil.copy2(backups[0], inf_path)
                        self._hide(inf_path)
                        restored_note = (
                            f"\n已还原第三方 autorun.inf：{os.path.basename(backups[0])}"
                        )
                    except OSError:
                        restored_note = "\n第三方 autorun.inf 还原失败，备份仍保留。"
            else:
                removed.append("（autorun.inf 非本工具生成，已保留）")

        for name in (ICON_FILENAME, LEGACY_ICON_FILENAME, BACKUP_ICON_FILENAME):
            p = os.path.join(root, name)
            if os.path.exists(p):
                self._clear_attrs(p)
                try:
                    os.remove(p)
                    removed.append(name)
                except OSError:
                    pass

        for path in glob.glob(os.path.join(root, "drive_icon_*.ico")):
            if not ICON_HASH_RE.match(os.path.basename(path)):
                continue
            self._clear_attrs(path)
            try:
                os.remove(path)
                removed.append(os.path.basename(path))
            except OSError:
                pass

        if backups and restored_note and "还原失败" not in restored_note:
            for p in backups:
                self._clear_attrs(p)
                try:
                    os.remove(p)
                except OSError:
                    pass

        try:
            (delete_registry or self._delete_registry_default)(entry.letter)
            removed.append("注册表项")
        except PermissionError:
            reg_denied = True
        except FileNotFoundError:
            pass

        if refresh and refresh_shell is not None:
            refresh_shell(entry.letter)
        return {
            "removed": removed,
            "restored_note": restored_note,
            "reg_denied": reg_denied,
        }

    def export_folder(
        self,
        parent: str,
        base_name: str,
        source_pil: Optional[Image.Image] = None,
        crop: Optional[NormalizedCrop] = None,
        style: Optional[RenderStyle] = None,
        source_ico: Optional[str] = None,
    ) -> dict:
        folder = os.path.join(parent, base_name)
        os.makedirs(folder, exist_ok=True)
        ico_path = os.path.join(folder, "icon.ico")
        if source_pil is not None:
            base = render_cropped_pil(source_pil, crop, None) if crop else source_pil
            if base is None:
                raise ValueError("裁剪区域无效")
            style = style or RenderStyle()
            self._clear_attrs(ico_path)
            save_multi_size_ico(
                base, ico_path, style.shape, style.radius_percent,
                style.stroke_px, style.stroke_color, style.shadow,
            )
            self._export_pngs_from_pil(base, style, folder)
            note = "包含 icon.ico + 7 个尺寸 PNG\n"
        else:
            if not source_ico or not os.path.exists(source_ico):
                raise OSError("没有可导出的图标")
            if os.path.exists(ico_path):
                self._clear_attrs(ico_path)
            shutil.copy2(source_ico, ico_path)
            self._clear_attrs(ico_path)
            self._export_pngs_from_ico(source_ico, folder)
            note = "内容为该磁盘当前图标，另含 7 个尺寸 PNG\n"
        count = len(glob.glob(os.path.join(folder, "icon_*.png")))
        return {"folder": folder, "ico_path": ico_path, "png_count": count, "note": note}

    @staticmethod
    def _export_pngs_from_ico(src: str, folder: str) -> None:
        with Image.open(src) as ic:
            sizes = sorted(ic.ico.sizes())
            for w, h in sizes:
                ic.size = (w, h)
                ic.convert("RGBA").save(os.path.join(folder, f"icon_{max(w, h)}.png"))

    @staticmethod
    def _export_pngs_from_pil(base: Image.Image, style: RenderStyle, folder: str) -> None:
        from .imaging import compose_frame

        w, h = base.size
        for size in (16, 24, 32, 48, 64, 128, 256):
            if w >= h:
                fw, fh = size, max(8, int(round(size * h / w)))
            else:
                fw, fh = max(8, int(round(size * w / h))), size
            frame = compose_frame(
                base, fw, fh, size, style.shape, style.radius_percent,
                style.stroke_px, style.stroke_color, style.shadow,
            )
            frame.save(os.path.join(folder, f"icon_{size}.png"))
