# -*- coding: utf-8 -*-
"""SessionStore：磁盘/草稿/选中态/全局样式的单向状态中枢。"""
from __future__ import annotations

from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import Dict, List, Optional

from PIL import Image

from .qt_compat import QImage, QRectF
from .models import DriveEntry, NormalizedCrop, RenderStyle
from .imaging import qimage_to_pil


@dataclass
class DriveDraft:
    image: QImage
    norm_crop: NormalizedCrop
    zoom: float = 1.0
    source_pil: Optional[Image.Image] = None
    crop: Optional[QRectF] = None
    pan: tuple = (0.0, 0.0)

    def ensure_pil(self) -> Image.Image:
        if self.source_pil is None:
            self.source_pil = qimage_to_pil(self.image)
        return self.source_pil

    @classmethod
    def from_state(cls, state: dict) -> "DriveDraft":
        norm = state.get("norm_crop")
        if not isinstance(norm, NormalizedCrop):
            norm = NormalizedCrop(0.0, 0.0, 1.0, 1.0)
        crop = state.get("crop")
        pan = state.get("pan") or (0.0, 0.0)
        try:
            pan = (float(pan[0]), float(pan[1]))
        except Exception:
            pan = (0.0, 0.0)
        return cls(
            image=state["image"],
            norm_crop=NormalizedCrop(
                norm.x, norm.y, norm.w, norm.h, norm.zoom, norm.lock_aspect
            ).clamp(),
            zoom=float(state.get("zoom", 1.0)),
            source_pil=state.get("source_pil"),
            crop=QRectF(crop) if isinstance(crop, QRectF) else None,
            pan=pan,
        )

    def to_state(self) -> dict:
        norm = NormalizedCrop(
            self.norm_crop.x, self.norm_crop.y,
            self.norm_crop.w, self.norm_crop.h,
            self.norm_crop.zoom, self.norm_crop.lock_aspect,
        ).clamp()
        return {
            "image": self.image,
            "source_pil": self.ensure_pil(),
            "norm_crop": norm,
            "crop": QRectF(self.crop) if isinstance(self.crop, QRectF) else QRectF(),
            "zoom": self.zoom,
            "pan": tuple(self.pan),
        }


class DraftStateMap(MutableMapping):
    """兼容旧 MainWindow._crop_states 的 state-dict 视图，底层仍是 DriveDraft。"""

    def __init__(self, session: "SessionStore"):
        self._session = session

    def __getitem__(self, key):
        if key not in self._session.drafts:
            raise KeyError(key)
        draft = self._session.drafts[key]
        return None if draft is None else draft.to_state()

    def __setitem__(self, key, value):
        if value is None:
            self._session.drafts[key] = None
        elif isinstance(value, DriveDraft):
            self._session.drafts[key] = value
        elif isinstance(value, dict):
            self._session.drafts[key] = DriveDraft.from_state(value)
        else:
            raise TypeError(f"unsupported draft state: {type(value).__name__}")

    def __delitem__(self, key):
        del self._session.drafts[key]

    def __iter__(self):
        return iter(self._session.drafts)

    def __len__(self):
        return len(self._session.drafts)


class SessionStore:
    def __init__(self):
        self.drives: List[DriveEntry] = []
        self.drafts: Dict[str, Optional[DriveDraft]] = {}
        self.active_identity: Optional[str] = None
        self.selected_identities: List[str] = []
        self.active_drive: Optional[DriveEntry] = None
        self.style = RenderStyle()
        self.write_registry = True

    def set_drives(self, drives: List[DriveEntry]) -> None:
        self.drives = list(drives)
        valid = {d.identity for d in self.drives}
        self.drafts = {
            identity: draft for identity, draft in self.drafts.items()
            if identity in valid and draft is not None
        }
        self.selected_identities = [
            identity for identity in self.selected_identities if identity in valid
        ]
        if self.active_identity in valid:
            self.active_drive = next(
                (d for d in self.drives if d.identity == self.active_identity), None
            )
        else:
            self.active_identity = None
            self.active_drive = None

    def current_drive(self) -> Optional[DriveEntry]:
        if self.active_drive is not None and (
            self.active_identity is None or self.active_drive.identity == self.active_identity
        ):
            return self.active_drive
        if self.active_identity is None:
            return None
        return next(
            (d for d in self.drives if d.identity == self.active_identity), None
        )

    def set_active_drive(self, entry: Optional[DriveEntry]) -> None:
        self.active_drive = entry
        self.active_identity = entry.identity if entry is not None else None

    def selected_drives(self) -> List[DriveEntry]:
        selected = set(self.selected_identities)
        return [d for d in self.drives if d.identity in selected]

    def set_selection(self, active_identity: Optional[str],
                      selected_identities: List[str]) -> None:
        valid = {d.identity for d in self.drives}
        self.active_identity = active_identity if active_identity in valid else None
        seen = set()
        self.selected_identities = []
        for identity in selected_identities:
            if identity in valid and identity not in seen:
                seen.add(identity)
                self.selected_identities.append(identity)
        if self.active_identity is not None:
            self.active_drive = next(
                (d for d in self.drives if d.identity == self.active_identity), None
            )
        else:
            self.active_drive = None

    def set_draft(self, identity: str, draft: Optional[DriveDraft]) -> None:
        self.drafts[identity] = draft

    def get_draft(self, identity: str) -> Optional[DriveDraft]:
        return self.drafts.get(identity)

    def pop_draft(self, identity: str) -> Optional[DriveDraft]:
        return self.drafts.pop(identity, None)

    def has_applicable_draft(self, identities: List[str]) -> bool:
        return any(self.drafts.get(identity) is not None for identity in identities)
