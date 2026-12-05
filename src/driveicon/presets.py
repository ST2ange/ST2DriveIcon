# -*- coding: utf-8 -*-
"""风格预设：形状 / 圆角 / 描边 / 阴影 / 注册表选项的持久化。"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from .constants import DEFAULT_RADIUS_PERCENT, DEFAULT_STROKE, SHAPE_SQUARE

DEFAULT_PRESET_NAME = "默认标准"
PRESET_ENV = "DRIVEICON_PRESET_PATH"


@dataclass
class StylePreset:
    name: str
    shape: str = SHAPE_SQUARE
    radius_percent: float = DEFAULT_RADIUS_PERCENT / 100.0
    lock_aspect: bool = True
    stroke_enabled: bool = False
    stroke_px: int = DEFAULT_STROKE
    stroke_color: tuple = (255, 255, 255, 255)
    shadow_enabled: bool = False
    shadow_angle: int = 45
    shadow_dist: int = 8
    shadow_opacity: int = 55
    shadow_blur: int = 6
    write_registry: bool = True
    builtin: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["stroke_color"] = list(self.stroke_color)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StylePreset":
        color = data.get("stroke_color", (255, 255, 255, 255))
        try:
            color = tuple(int(x) for x in color)
            if len(color) != 4:
                color = (255, 255, 255, 255)
        except Exception:
            color = (255, 255, 255, 255)
        shape = str(data.get("shape", SHAPE_SQUARE))
        if shape not in ("square", "rounded", "circle"):
            shape = SHAPE_SQUARE
        radius = max(0.0, min(0.5, float(
            data.get("radius_percent", DEFAULT_RADIUS_PERCENT / 100.0)
        )))
        return cls(
            name=str(data.get("name", "")).strip() or "未命名",
            shape=shape,
            radius_percent=radius,
            lock_aspect=bool(data.get("lock_aspect", True)),
            stroke_enabled=bool(data.get("stroke_enabled", False)),
            stroke_px=max(1, min(24, int(data.get("stroke_px", DEFAULT_STROKE)))),
            stroke_color=color,
            shadow_enabled=bool(data.get("shadow_enabled", False)),
            shadow_angle=int(data.get("shadow_angle", 45)) % 360,
            shadow_dist=max(0, min(40, int(data.get("shadow_dist", 8)))),
            shadow_opacity=max(0, min(100, int(data.get("shadow_opacity", 55)))),
            shadow_blur=max(0, min(24, int(data.get("shadow_blur", 6)))),
            write_registry=bool(data.get("write_registry", True)),
            builtin=False,
        )


class PresetStore:
    """内置默认预设 + 用户自定义预设。"""

    def __init__(self, path: Optional[str] = None):
        self.path = path or os.environ.get(PRESET_ENV) or os.path.join(
            os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
            "DriveIconStudio",
            "presets.json",
        )
        self._custom: List[StylePreset] = []
        self.load()

    @staticmethod
    def default_preset() -> StylePreset:
        return StylePreset(name=DEFAULT_PRESET_NAME, builtin=True)

    def presets(self) -> List[StylePreset]:
        return [self.default_preset()] + [StylePreset.from_dict(p.to_dict()) for p in self._custom]

    def names(self) -> List[str]:
        return [p.name for p in self.presets()]

    def get(self, name: str) -> Optional[StylePreset]:
        for preset in self.presets():
            if preset.name == name:
                return preset
        return None

    def is_builtin(self, name: str) -> bool:
        return name == DEFAULT_PRESET_NAME

    def save(self, preset: StylePreset) -> None:
        name = preset.name.strip()
        if not name:
            raise ValueError("预设名不能为空")
        if name == DEFAULT_PRESET_NAME:
            raise ValueError("不能覆盖内置默认预设")
        preset.name = name
        preset.builtin = False
        replaced = False
        for index, old in enumerate(self._custom):
            if old.name == name:
                self._custom[index] = preset
                replaced = True
                break
        if not replaced:
            self._custom.append(preset)
        self._persist()

    def delete(self, name: str) -> bool:
        if self.is_builtin(name):
            return False
        before = len(self._custom)
        self._custom = [p for p in self._custom if p.name != name]
        if len(self._custom) == before:
            return False
        self._persist()
        return True

    def load(self) -> None:
        self._custom = []
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            items = raw.get("presets", raw) if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                return
            for item in items:
                if not isinstance(item, dict):
                    continue
                preset = StylePreset.from_dict(item)
                if preset.name != DEFAULT_PRESET_NAME:
                    self._custom.append(preset)
        except Exception:
            self._custom = []

    def _persist(self) -> None:
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        payload = {
            "version": 1,
            "presets": [p.to_dict() for p in self._custom],
        }
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
