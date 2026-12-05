# -*- coding: utf-8 -*-
"""领域模型：磁盘条目、归一化裁剪、渲染样式。"""
from dataclasses import dataclass
from typing import Optional, Tuple
from .constants import (
    DRIVE_CDROM, DRIVE_FIXED, DRIVE_RAMDISK, DRIVE_REMOTE, DRIVE_REMOVABLE,
    DEFAULT_RADIUS_PERCENT, SHAPE_SQUARE,
)

@dataclass
class DriveEntry:
    letter: str          # 'F'
    root: str            # 'F:\\'
    drive_type: int
    label: str
    fs: str
    free: int
    total: int
    serial: str = ""     # 卷序列号，用于区分“同一盘符换了设备”

    @property
    def identity(self) -> str:
        """卷身份：盘符 + 序列号；序列号不可用时退回根路径。"""
        return f"{self.letter}:{self.serial or self.root}"

    @property
    def is_removable(self) -> bool:
        return self.drive_type == DRIVE_REMOVABLE

    @property
    def type_text(self) -> str:
        return {
            DRIVE_REMOVABLE: "可移动磁盘",
            DRIVE_FIXED: "本地磁盘",
            DRIVE_REMOTE: "网络驱动器",
            DRIVE_CDROM: "光驱",
            DRIVE_RAMDISK: "内存盘",
        }.get(self.drive_type, "未知设备")

    @property
    def usage_percent(self) -> float:
        if self.total <= 0:
            return 0.0
        return max(0.0, min(100.0, (1.0 - self.free / self.total) * 100.0))


@dataclass
class NormalizedCrop:
    """裁剪框，坐标均为原图宽高的归一化比例 [0, 1]。"""
    x: float
    y: float
    w: float
    h: float
    zoom: float = 1.0
    lock_aspect: bool = True

    def clamp(self) -> "NormalizedCrop":
        self.w = max(1e-9, min(1.0, float(self.w)))
        self.h = max(1e-9, min(1.0, float(self.h)))
        self.x = max(0.0, min(float(self.x), 1.0 - self.w))
        self.y = max(0.0, min(float(self.y), 1.0 - self.h))
        return self

    def to_pixel_box(self, img_w: int, img_h: int) -> Tuple[int, int, int, int]:
        self.clamp()
        x1 = int(round(self.x * img_w))
        y1 = int(round(self.y * img_h))
        x2 = int(round((self.x + self.w) * img_w))
        y2 = int(round((self.y + self.h) * img_h))
        x1 = max(0, min(x1, max(0, img_w - 1)))
        y1 = max(0, min(y1, max(0, img_h - 1)))
        x2 = max(x1 + 1, min(x2, img_w))
        y2 = max(y1 + 1, min(y2, img_h))
        return x1, y1, x2, y2


@dataclass(frozen=True)
class RenderStyle:
    """预览、导出、写盘共用的轻量样式值对象。"""
    shape: str = SHAPE_SQUARE
    radius_percent: float = DEFAULT_RADIUS_PERCENT / 100.0
    stroke_px: int = 0
    stroke_color: Tuple[int, int, int, int] = (255, 255, 255, 255)
    shadow: Optional[Tuple[float, float, int, float]] = None
