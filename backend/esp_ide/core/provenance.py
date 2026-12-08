"""Provenance and verification metadata for hardware, components, and packages."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class VerificationStatus(str, Enum):
    """Separates confirmed datasheet facts from inferred or unverified data."""

    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    UNVERIFIED = "unverified"


class Provenance(BaseModel):
    """Traceability record for technical data."""

    source: str = Field(..., description="Origin of the technical data (datasheet, schematic, community).")
    source_url: str | None = Field(default=None, description="Optional reference URL.")
    version: str = Field(default="1.0", description="Document or dataset version.")
    verification_status: VerificationStatus = Field(
        default=VerificationStatus.UNVERIFIED,
        description="Whether the data was verified against official docs/hardware.",
    )
    notes: str | None = Field(default=None, description="Revision caveats or notes.")
