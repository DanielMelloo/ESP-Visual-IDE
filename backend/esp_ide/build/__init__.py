"""PlatformIO build, upload, and serial monitor layer (contract prepared for Phase 3)."""

from __future__ import annotations

from pydantic import BaseModel


class BuildTarget(BaseModel):
    framework: str
    platformio_platform: str
    platformio_board: str
    upload_port: str | None = None
