"""Manifest and trust models for versioned hardware/component packages."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field

from esp_ide.core.provenance import Provenance


class PackageKind(str, Enum):
    HARDWARE = "hardware"
    COMPONENTS = "components"
    LIBRARY_ADAPTER = "library_adapter"
    BUNDLE = "bundle"


class TrustLevel(str, Enum):
    """External packages are treated as untrusted data until explicitly verified."""

    BUILTIN = "builtin"
    VERIFIED = "verified"
    UNTRUSTED = "untrusted"


class PackageCompatibility(BaseModel):
    ide_version: str = Field(default=">=0.1.0")
    frameworks: list[str] = Field(default_factory=list)
    mcu_families: list[str] = Field(default_factory=list)


class PackageContents(BaseModel):
    mcus: list[str] = Field(default_factory=list)
    boards: list[str] = Field(default_factory=list)
    components: list[str] = Field(default_factory=list)
    adapters: list[str] = Field(default_factory=list)


class PackageManifest(BaseModel):
    schema_version: str = Field(default="1.0.0")
    id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9._-]*$")
    name: str
    version: str
    kind: PackageKind = PackageKind.HARDWARE
    author: str = "Unknown"
    description: str = ""
    compatibility: PackageCompatibility = Field(default_factory=PackageCompatibility)
    contents: PackageContents = Field(default_factory=PackageContents)
    provenance: Provenance | None = None


class LoadedPackage(BaseModel):
    manifest: PackageManifest
    trust_level: TrustLevel
    source_path: str
    loaded_mcus: list[str] = Field(default_factory=list)
    loaded_boards: list[str] = Field(default_factory=list)
    loaded_components: list[str] = Field(default_factory=list)
    loaded_adapters: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
