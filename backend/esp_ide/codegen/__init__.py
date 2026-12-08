"""IR/AST and C++ code generation layer (contract prepared for Phase 3)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class GeneratedFile(BaseModel):
    path: str
    content: str
    source_block_map: dict[int, str] = Field(default_factory=dict)


class CodegenResult(BaseModel):
    files: list[GeneratedFile] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
