"""Canvas-independent Intermediate Representation (IR/AST) for embedded firmware generation."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union
from pydantic import BaseModel, Field

from esp_ide.blocks.models import DataType


class SourceRef(BaseModel):
    """Links every IR statement/expression back to its origin visual block."""

    graph_id: str
    node_id: str

    @property
    def tag(self) -> str:
        return f"{self.graph_id}:{self.node_id}"


# --- Expressions ---


class LiteralExpr(BaseModel):
    kind: Literal["literal"] = "literal"
    data_type: DataType
    value: Any
    source: SourceRef | None = None


class VariableExpr(BaseModel):
    kind: Literal["variable"] = "variable"
    name: str
    data_type: DataType
    source: SourceRef | None = None


class GpioReadExpr(BaseModel):
    kind: Literal["gpio_read"] = "gpio_read"
    gpio: int
    pin_symbol: str | None = None
    analog: bool = False
    source: SourceRef | None = None


class MillisExpr(BaseModel):
    kind: Literal["millis"] = "millis"
    source: SourceRef | None = None


class BinaryExpr(BaseModel):
    kind: Literal["binary"] = "binary"
    operator: str
    left: ExprIR
    right: ExprIR
    source: SourceRef | None = None


class UnaryExpr(BaseModel):
    kind: Literal["unary"] = "unary"
    operator: str
    operand: ExprIR
    source: SourceRef | None = None


class LoopIndexExpr(BaseModel):
    kind: Literal["loop_index"] = "loop_index"
    var_name: str
    source: SourceRef | None = None


class RawCppExpr(BaseModel):
    """Adapter-emitted typed C++ expression (from LibraryAdapterDefinition)."""

    kind: Literal["raw_cpp_expr"] = "raw_cpp_expr"
    code: str
    source: SourceRef | None = None


ExprIR = Annotated[
    Union[
        LiteralExpr,
        VariableExpr,
        GpioReadExpr,
        MillisExpr,
        BinaryExpr,
        UnaryExpr,
        LoopIndexExpr,
        RawCppExpr,
    ],
    Field(discriminator="kind"),
]


# --- Statements ---


class PinModeStmt(BaseModel):
    kind: Literal["pin_mode"] = "pin_mode"
    gpio: int
    pin_symbol: str | None = None
    arduino_mode: str = Field(..., description="OUTPUT, INPUT, INPUT_PULLUP, INPUT_PULLDOWN")
    source: SourceRef | None = None


class DigitalWriteStmt(BaseModel):
    kind: Literal["digital_write"] = "digital_write"
    gpio: int
    pin_symbol: str | None = None
    level: ExprIR
    source: SourceRef | None = None


class PwmWriteStmt(BaseModel):
    kind: Literal["pwm_write"] = "pwm_write"
    gpio: int
    pin_symbol: str | None = None
    duty: ExprIR
    frequency_hz: int = 5000
    resolution_bits: int = 8
    source: SourceRef | None = None


class DacWriteStmt(BaseModel):
    kind: Literal["dac_write"] = "dac_write"
    gpio: int
    pin_symbol: str | None = None
    value: ExprIR
    source: SourceRef | None = None


class DelayStmt(BaseModel):
    kind: Literal["delay"] = "delay"
    ms: ExprIR
    source: SourceRef | None = None


class SerialBeginStmt(BaseModel):
    kind: Literal["serial_begin"] = "serial_begin"
    baud_rate: int = 115200
    source: SourceRef | None = None


class SerialPrintStmt(BaseModel):
    kind: Literal["serial_print"] = "serial_print"
    value: ExprIR
    newline: bool = True
    source: SourceRef | None = None


class VarAssignStmt(BaseModel):
    kind: Literal["var_assign"] = "var_assign"
    name: str
    value: ExprIR
    source: SourceRef | None = None


class IfElseStmt(BaseModel):
    kind: Literal["if_else"] = "if_else"
    condition: ExprIR
    then_body: list[StmtIR] = Field(default_factory=list)
    else_body: list[StmtIR] = Field(default_factory=list)
    source: SourceRef | None = None


class RepeatStmt(BaseModel):
    kind: Literal["repeat"] = "repeat"
    index_var: str
    count: ExprIR
    body: list[StmtIR] = Field(default_factory=list)
    source: SourceRef | None = None


class CommentStmt(BaseModel):
    kind: Literal["comment"] = "comment"
    text: str
    source: SourceRef | None = None


class RawCppStmt(BaseModel):
    """Adapter-emitted C++ statement (from LibraryAdapterDefinition)."""

    kind: Literal["raw_cpp_stmt"] = "raw_cpp_stmt"
    code: str
    source: SourceRef | None = None


StmtIR = Annotated[
    Union[
        PinModeStmt,
        DigitalWriteStmt,
        PwmWriteStmt,
        DacWriteStmt,
        DelayStmt,
        SerialBeginStmt,
        SerialPrintStmt,
        VarAssignStmt,
        IfElseStmt,
        RepeatStmt,
        CommentStmt,
        RawCppStmt,
    ],
    Field(discriminator="kind"),
]

# Resolve forward recursive references
BinaryExpr.model_rebuild()
UnaryExpr.model_rebuild()
IfElseStmt.model_rebuild()
RepeatStmt.model_rebuild()


class PinConstantIR(BaseModel):
    gpio: int
    symbol: str
    physical_pin: int | None = None
    silkscreen: str | None = None
    mode: str
    initial_state: str
    pull: str
    notes: str = ""


class VariableDeclIR(BaseModel):
    id: str
    name: str
    data_type: DataType
    initial_value: Any
    is_const: bool = False
    notes: str = ""


class FunctionIR(BaseModel):
    id: str
    name: str
    c_name: str
    kind: str = Field(..., description="event, interrupt, timer, function")
    is_isr: bool = False
    body: list[StmtIR] = Field(default_factory=list)


class ProgramIR(BaseModel):
    """Complete hardware-aware Intermediate Representation ready for C++ emission."""

    schema_version: str = Field(default="1.0.0")
    project_name: str
    board_id: str
    board_model: str
    mcu_id: str
    mcu_model: str
    framework: str = "arduino"
    platformio_platform: str = "espressif32"
    platformio_board: str = "esp32doit-devkit-v1"
    lib_deps: list[str] = Field(default_factory=list)
    includes: list[str] = Field(default_factory=lambda: ["<Arduino.h>"])
    global_declarations: list[str] = Field(default_factory=list)
    pin_constants: list[PinConstantIR] = Field(default_factory=list)
    variables: list[VariableDeclIR] = Field(default_factory=list)
    functions: list[FunctionIR] = Field(default_factory=list)
    setup_body: list[StmtIR] = Field(default_factory=list)
    loop_body: list[StmtIR] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
