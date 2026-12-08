"""Library adapters layer (contract prepared for Phase 5)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LibraryAdapterSpec(BaseModel):
    """Describes how a C++ library API maps to visual blocks in future phases."""

    schema_version: str = Field(default="1.0.0")
    id: str
    library_name: str
    library_version: str
    frameworks: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    blocks: list[str] = Field(default_factory=list)
