"""Diagnostic and validation report models."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class DiagnosticSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class Diagnostic(BaseModel):
    code: str
    severity: DiagnosticSeverity
    message: str
    suggestion: str | None = None
    gpio: int | None = None
    graph_id: str | None = None
    node_id: str | None = None
    edge_id: str | None = None
    target_kind: str = Field(
        default="project",
        description="project, board, mcu, gpio, component, block, edge, graph, variable",
    )
    target_id: str | None = None


class ValidationReport(BaseModel):
    valid: bool
    error_count: int
    warning_count: int
    info_count: int
    diagnostics: list[Diagnostic] = Field(default_factory=list)
