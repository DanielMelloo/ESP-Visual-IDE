"""Typed block, port, edge, and variable models (PRD Sections 6, 7, 8, 15)."""

from __future__ import annotations

from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class PortKind(str, Enum):
    """Distinct connection kinds enforced by PRD Section 7."""

    EXEC = "exec"
    DATA = "data"
    GPIO_REF = "gpio_ref"
    COMPONENT_REF = "component_ref"


class DataType(str, Enum):
    """Typed data payloads carried across DATA ports and project variables."""

    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    STRING = "string"
    ANY = "any"


class PortDirection(str, Enum):
    INPUT = "input"
    OUTPUT = "output"


class BlockCategory(str, Enum):
    ENTRY = "entry"
    GPIO = "gpio"
    LOGIC = "logic"
    DATA = "data"
    TIME = "time"
    COMMUNICATION = "communication"
    HARDWARE = "hardware"
    MODULES = "modules"


class PortDefinition(BaseModel):
    id: str
    label: str
    direction: PortDirection
    kind: PortKind
    data_type: DataType | None = None
    required: bool = False
    multiple: bool = Field(
        default=False,
        description="Whether this port accepts multiple simultaneous connections.",
    )


class PropertyOption(BaseModel):
    value: str
    label: str


class PropertyDefinition(BaseModel):
    key: str
    label: str
    kind: str = Field(
        ...,
        description="string, number, boolean, select, gpio, variable",
    )
    default: Any = None
    required: bool = False
    options: list[PropertyOption] = Field(default_factory=list)
    min_value: float | None = None
    max_value: float | None = None
    help_text: str | None = None


class BlockDefinition(BaseModel):
    """Schema of a block available in the block library."""

    type: str = Field(..., description="Unique block type id, e.g. 'gpio.digital_write'.")
    title: str
    category: BlockCategory
    description: str
    singleton_in_graph: bool = False
    allowed_graphs: list[str] = Field(
        default_factory=lambda: ["setup", "loop", "event", "interrupt", "timer", "function"]
    )
    isr_safe: bool = Field(
        default=True,
        description="Whether this block is safe to execute inside an interrupt routine.",
    )
    required_gpio_capability: str | None = Field(
        default=None,
        description="Optional MCU capability required on the referenced GPIO (e.g., digital_out, pwm, adc, dac).",
    )
    ports: list[PortDefinition] = Field(default_factory=list)
    properties: list[PropertyDefinition] = Field(default_factory=list)

    def get_port(self, port_id: str) -> PortDefinition | None:
        for p in self.ports:
            if p.id == port_id:
                return p
        return None


class NodePosition(BaseModel):
    """Pure visual layout hint; never affects logical code generation."""

    x: float = 0.0
    y: float = 0.0


class BlockNode(BaseModel):
    """Canvas-independent logical block instance stored inside a GraphContainer."""

    id: str
    type: str
    label: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)
    position: NodePosition = Field(default_factory=NodePosition)
    comment: str = ""


class GraphEdge(BaseModel):
    """Typed connection between an output port and an input port."""

    id: str
    source_node: str
    source_port: str
    target_node: str
    target_port: str
    kind: PortKind


class ProjectVariable(BaseModel):
    """Typed global/project variable usable across Setup, Loop, Events, and Functions."""

    id: str
    name: str = Field(..., pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    data_type: DataType = DataType.INT
    initial_value: Any = 0
    is_const: bool = False
    notes: str = ""
