# -*- coding: utf-8 -*-
"""工程快照：每盘应用后保留可继续编辑的 PSD 式工程。

所有文件写入 app_storage_dir()/DriveIconStudio_projects，绝不写目标磁盘根目录。
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Optional, Tuple

from PIL import Image

from .constants import app_storage_dir
from .models import DriveEntry, NormalizedCrop, RenderStyle

PROJECTS_DIRNAME = "DriveIconStudio_projects"
SOURCE_FILENAME = "source.png"
PROJECT_FILENAME = "project.json"


def _safe_key(text: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z_]+", "_", text or "")
    return cleaned.strip("_") or "drive"


@dataclass
class DriveProject:
    identity: str
    letter: str
    serial: str
    label: str
    saved_at: float
    norm_crop: NormalizedCrop
    zoom: float
    pan: Tuple[float, float]
    style: RenderStyle
    stroke_enabled: bool
    shadow_enabled: bool
    write_registry: bool
    source_pil: Image.Image
    folder: str = ""

    def to_dict(self) -> dict:
        return {
            "identity": self.identity,
            "letter": self.letter,
            "serial": self.serial,
            "label": self.label,
            "saved_at": self.saved_at,
            "norm_crop": {
                "x": self.norm_crop.x, "y": self.norm_crop.y,
                "w": self.norm_crop.w, "h": self.norm_crop.h,
                "zoom": self.norm_crop.zoom,
                "lock_aspect": self.norm_crop.lock_aspect,
            },
            "zoom": self.zoom,
            "pan": [self.pan[0], self.pan[1]],
            "style": {
                "shape": self.style.shape,
                "radius_percent": self.style.radius_percent,
                "stroke_enabled": self.stroke_enabled,
                "stroke_px": self.style.stroke_px,
                "stroke_color": list(self.style.stroke_color),
                "shadow_enabled": self.shadow_enabled,
                "shadow_angle": int(self.style.shadow[1]) if self.style.shadow else 45,
                "shadow_dist": int(self.style.shadow[0]) if self.style.shadow else 8,
                "shadow_opacity": int(self.style.shadow[2]) if self.style.shadow else 55,
                "shadow_blur": int(self.style.shadow[3]) if self.style.shadow else 6,
                "write_registry": self.write_registry,
            },
        }


class DriveProjectStore:
    """每盘工程快照的保存 / 查找 / 读取。"""

    def __init__(self, root: Optional[str] = None):
        self.root = root or os.path.join(app_storage_dir(), PROJECTS_DIRNAME)

    # ---------- 路径

    @staticmethod
    def _entry_keys(entry: DriveEntry) -> list:
        keys = []
        if entry.identity:
            keys.append(_safe_key(entry.identity.replace(":", "_")))
        if entry.serial:
            keys.append(_safe_key(f"{entry.letter}_{entry.serial}"))
            keys.append(_safe_key(entry.serial))
        if entry.root:
            keys.append(_safe_key(entry.letter))
        ordered = []
        for key in keys:
            if key and key not in ordered:
                ordered.append(key)
        return ordered

    @staticmethod
    def _serial_key(serial: str) -> str:
        return _safe_key(f"serial_{serial}")

    def folder_for(self, entry: DriveEntry) -> str:
        """同一块物理盘统一落到 serial 目录，避免换盘符后出现多份快照。"""
        if entry.serial:
            return os.path.join(self.root, self._serial_key(entry.serial))
        return os.path.join(self.root, self._entry_keys(entry)[0])

    # ---------- 写入

    def save_project(
        self,
        entry: DriveEntry,
        source_pil: Image.Image,
        norm_crop: NormalizedCrop,
        zoom: float,
        pan,
        style: RenderStyle,
        stroke_enabled: bool,
        shadow_enabled: bool,
        write_registry: bool,
    ) -> bool:
        tmp_png = ""
        tmp_json = ""
        try:
            folder = self.folder_for(entry)
            os.makedirs(folder, exist_ok=True)
            source = source_pil if source_pil.mode == "RGBA" else source_pil.convert("RGBA")
            project = DriveProject(
                identity=entry.identity,
                letter=entry.letter,
                serial=entry.serial or "",
                label=entry.label or "",
                saved_at=time.time(),
                norm_crop=NormalizedCrop(
                    norm_crop.x, norm_crop.y, norm_crop.w, norm_crop.h,
                    norm_crop.zoom, norm_crop.lock_aspect,
                ).clamp(),
                zoom=float(zoom),
                pan=(float(pan[0]), float(pan[1])),
                style=style,
                stroke_enabled=bool(stroke_enabled),
                shadow_enabled=bool(shadow_enabled),
                write_registry=bool(write_registry),
                source_pil=source,
                folder=folder,
            )
            tmp_png = os.path.join(folder, SOURCE_FILENAME + ".tmp")
            tmp_json = os.path.join(folder, PROJECT_FILENAME + ".tmp")
            source.save(tmp_png, format="PNG")
            os.replace(tmp_png, os.path.join(folder, SOURCE_FILENAME))

            with open(tmp_json, "w", encoding="utf-8") as f:
                json.dump(project.to_dict(), f, ensure_ascii=False, indent=2)
            os.replace(tmp_json, os.path.join(folder, PROJECT_FILENAME))
            if entry.serial:
                self._prune_serial_duplicates(entry)
            return True
        except Exception:
            return False
        finally:
            for path in (tmp_png, tmp_json):
                if os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass

    # ---------- 查找

    def _prune_serial_duplicates(self, entry: DriveEntry) -> None:
        """同一 serial 只保留 canonical 目录，清掉旧盘符遗留的快照目录。"""
        if not entry.serial or not os.path.isdir(self.root):
            return
        keep = os.path.abspath(self.folder_for(entry))
        for name in os.listdir(self.root):
            folder = os.path.join(self.root, name)
            if not os.path.isdir(folder) or os.path.abspath(folder) == keep:
                continue
            data = self._read_json(folder)
            if not data or data.get("serial") != entry.serial:
                continue
            for filename in (SOURCE_FILENAME, PROJECT_FILENAME):
                path = os.path.join(folder, filename)
                if os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            try:
                os.rmdir(folder)
            except OSError:
                pass

    def _candidate_folders(self, entry: DriveEntry) -> list:
        folders = []
        direct = self.folder_for(entry)
        if os.path.isdir(direct):
            folders.append(direct)
        if not os.path.isdir(self.root):
            return folders
        wanted = []
        if entry.identity:
            wanted.append(entry.identity)
        if entry.serial:
            wanted.append(entry.serial)
        for name in sorted(os.listdir(self.root)):
            folder = os.path.join(self.root, name)
            if not os.path.isdir(folder) or folder in folders:
                continue
            data = self._read_json(folder)
            if not data:
                continue
            if data.get("identity") in wanted or (
                entry.serial and data.get("serial") == entry.serial
            ):
                folders.append(folder)
        return folders

    @staticmethod
    def _read_json(folder: str) -> Optional[dict]:
        path = os.path.join(folder, PROJECT_FILENAME)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def find_project(self, entry: DriveEntry) -> Optional[str]:
        """同 serial 取 saved_at 最新的工程；无 serial 时才只按 identity 匹配。"""
        parsed = []
        for folder in self._candidate_folders(entry):
            data = self._read_json(folder)
            if not data:
                continue
            if not os.path.exists(os.path.join(folder, SOURCE_FILENAME)):
                continue
            parsed.append((float(data.get("saved_at") or 0.0), folder, data))

        if entry.serial:
            same_serial = [
                item for item in parsed
                if item[2].get("serial") == entry.serial
            ]
            if same_serial:
                same_serial.sort(key=lambda item: item[0], reverse=True)
                return same_serial[0][1]

        for _saved, folder, data in parsed:
            if data.get("identity") == entry.identity:
                return folder
        return None

    def has_project(self, entry: Optional[DriveEntry]) -> bool:
        if entry is None:
            return False
        return self.find_project(entry) is not None

    # ---------- 读取

    def load_project(self, entry: DriveEntry) -> Optional[DriveProject]:
        folder = self.find_project(entry)
        if folder is None:
            return None
        data = self._read_json(folder)
        if not data:
            return None
        source_path = os.path.join(folder, SOURCE_FILENAME)
        try:
            with Image.open(source_path) as img:
                source = img.convert("RGBA")
                source.load()
        except Exception:
            return None
        try:
            norm = data.get("norm_crop") or {}
            crop = NormalizedCrop(
                float(norm.get("x", 0.0)), float(norm.get("y", 0.0)),
                float(norm.get("w", 1.0)), float(norm.get("h", 1.0)),
                float(norm.get("zoom", 1.0)),
                bool(norm.get("lock_aspect", True)),
            ).clamp()
            pan = data.get("pan") or [0.0, 0.0]
            style_raw = data.get("style") or {}
            color = style_raw.get("stroke_color") or [255, 255, 255, 255]
            color = tuple(int(x) for x in color)
            if len(color) != 4:
                color = (255, 255, 255, 255)
            shadow_enabled = bool(style_raw.get("shadow_enabled", False))
            shadow = None
            if shadow_enabled:
                shadow = (
                    float(style_raw.get("shadow_dist", 8)),
                    float(style_raw.get("shadow_angle", 45)),
                    int(style_raw.get("shadow_opacity", 55)),
                    float(style_raw.get("shadow_blur", 6)),
                )
            style = RenderStyle(
                shape=str(style_raw.get("shape", "square")),
                radius_percent=float(style_raw.get("radius_percent", 0.22)),
                stroke_px=int(style_raw.get("stroke_px", 6)),
                stroke_color=color,
                shadow=shadow,
            )
            return DriveProject(
                identity=str(data.get("identity", entry.identity)),
                letter=str(data.get("letter", entry.letter)),
                serial=str(data.get("serial", entry.serial or "")),
                label=str(data.get("label", entry.label or "")),
                saved_at=float(data.get("saved_at", 0.0)),
                norm_crop=crop,
                zoom=float(data.get("zoom", 1.0)),
                pan=(float(pan[0]), float(pan[1])),
                style=style,
                stroke_enabled=bool(style_raw.get("stroke_enabled", False)),
                shadow_enabled=shadow_enabled,
                write_registry=bool(style_raw.get("write_registry", True)),
                source_pil=source,
                folder=folder,
            )
        except Exception:
            return None

    def delete_project(self, entry: DriveEntry) -> bool:
        folder = self.find_project(entry)
        if folder is None:
            return False
        try:
            for name in (SOURCE_FILENAME, PROJECT_FILENAME):
                path = os.path.join(folder, name)
                if os.path.exists(path):
                    os.remove(path)
            os.rmdir(folder)
            return True
        except Exception:
            return False
