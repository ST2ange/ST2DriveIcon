# -*- coding: utf-8 -*-
"""磁盘风险策略：纯判定，不弹窗、不写盘。

判定优先级：READONLY > SYSTEM > BOOT_PE > NORMAL。
普通 NORMAL 盘保持“点应用直接写入”的产品语义。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional

from .constants import AUTORUN_FILENAME, AUTORUN_MARKER
from .models import DriveEntry
from . import win32_api as win32


class RiskLevel(Enum):
    NORMAL = "NORMAL"
    READONLY = "READONLY"
    BOOT_PE = "BOOT_PE"
    SYSTEM = "SYSTEM"


@dataclass
class DrivePolicyResult:
    level: RiskLevel
    badge: str = ""
    reasons: List[str] = field(default_factory=list)
    allow_write: bool = True
    require_confirm: bool = False


def _system_letter(system_drive: Optional[str]) -> str:
    raw = system_drive or os.environ.get("SystemDrive", "C:")
    raw = (raw or "C:").strip()
    return raw[0].upper() if raw else "C"


def _has_any(root: str, paths: List[str]) -> bool:
    for rel in paths:
        if os.path.exists(os.path.join(root, rel)):
            return True
    return False


def _third_party_autorun(root: str, letter: str = "") -> bool:
    path = os.path.join(root, AUTORUN_FILENAME)
    if not os.path.exists(path):
        return False
    try:
        content = win32._read_autorun_text(letter, root)
    except Exception:
        return False
    return bool(content.strip()) and AUTORUN_MARKER not in content


def assess_drive_policy(entry: DriveEntry,
                        system_drive: Optional[str] = None) -> DrivePolicyResult:
    """只读探测磁盘并返回风险级别；不做任何写入。"""
    root = entry.root
    reasons: List[str] = []
    exists = os.path.exists(root)

    readonly = False
    try:
        readonly = bool(win32.is_volume_readonly(root))
    except Exception:
        readonly = False
    if readonly:
        reasons.append("卷标记为只读/写保护（FILE_READ_ONLY_VOLUME）")
    elif exists and not os.access(root, os.W_OK):
        readonly = True
        reasons.append("当前用户对磁盘根目录没有写权限")

    sys_letter = _system_letter(system_drive)
    system = entry.letter.upper() == sys_letter
    if system:
        reasons.append(f"{entry.letter}: 是当前 Windows 系统盘")
    elif exists and os.path.exists(
        os.path.join(root, "Windows", "System32", "ntoskrnl.exe")
    ):
        system = True
        reasons.append("检测到 Windows 系统文件（Windows\\System32\\ntoskrnl.exe）")

    boot_features = [
        "bootmgr",
        "BOOTNXT",
        "EFI\\Microsoft\\Boot",
        "EFI\\BOOT",
        "Sources\\boot.wim",
        "BOOT\\BCD",
    ]
    boot_hit = exists and _has_any(root, boot_features)
    if boot_hit:
        reasons.append("检测到 PE/引导文件（bootmgr/EFI/Boot/BCD/boot.wim）")

    try:
        fs = (entry.fs or "").upper()
        small_fat = (
            exists and entry.total <= 2 * 1024 ** 3
            and (fs.startswith("FAT") or fs == "EXFAT")
        )
        if small_fat and (os.path.isdir(os.path.join(root, "EFI"))
                          or _third_party_autorun(root, entry.letter)):
            boot_hit = True
            reasons.append("小容量 FAT/FAT32 盘含 EFI 或第三方 autorun.inf")
    except Exception:
        pass

    if readonly:
        level = RiskLevel.READONLY
        badge = "[只读]"
    elif system:
        level = RiskLevel.SYSTEM
        badge = "[系统盘]"
    elif boot_hit:
        level = RiskLevel.BOOT_PE
        badge = "[PE/引导]"
    else:
        level = RiskLevel.NORMAL
        badge = ""

    return DrivePolicyResult(
        level=level,
        badge=badge,
        reasons=reasons,
        allow_write=not readonly,
        require_confirm=bool(system or boot_hit),
    )
