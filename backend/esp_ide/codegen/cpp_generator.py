"""Deterministic C++ / Arduino / PlatformIO generator from ProgramIR with line-to-block mapping."""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

from esp_ide.blocks.models import DataType
from esp_ide.codegen import CodegenResult, GeneratedFile
from esp_ide.codegen.ir import (
    BinaryExpr,
    CommentStmt,
    DacWriteStmt,
    DelayStmt,
    DigitalWriteStmt,
    ExprIR,
    GpioReadExpr,
    IfElseStmt,
    LiteralExpr,
    LoopIndexExpr,
    MillisExpr,
    PinModeStmt,
    ProgramIR,
    PwmWriteStmt,
    RawCppExpr,
    RawCppStmt,
    RepeatStmt,
    SerialBeginStmt,
    SerialPrintStmt,
    StmtIR,
    UnaryExpr,
    VarAssignStmt,
    VariableExpr,
)

USER_REGION_PATTERN = re.compile(
    r"(// <<< USER_CODE_BEGIN:([a-zA-Z0-9_]+) >>>\n)(.*?)(// <<< USER_CODE_END:\2 >>>)",
    re.DOTALL,
)


def _cpp_type(data_type: DataType) -> str:
    return {
        DataType.INT: "int32_t",
        DataType.FLOAT: "float",
        DataType.BOOL: "bool",
        DataType.STRING: "String",
        DataType.ANY: "String",
    }[data_type]


def _cpp_literal(data_type: DataType, value: object) -> str:
    if data_type == DataType.BOOL:
        return "true" if bool(value) else "false"
    if data_type == DataType.INT:
        try:
            return str(int(value))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return "0"
    if data_type == DataType.FLOAT:
        try:
            num = float(value)  # type: ignore[arg-type]
            return f"{num}f"
        except (TypeError, ValueError):
            return "0.0f"
    # STRING / ANY
    return json.dumps(str(value), ensure_ascii=False)


def _pin_ref(gpio: int, symbol: str | None) -> str:
    return symbol if symbol else str(gpio)


def _emit_expr(expr: ExprIR) -> str:
    if isinstance(expr, LiteralExpr):
        return _cpp_literal(expr.data_type, expr.value)
    if isinstance(expr, VariableExpr):
        return expr.name
    if isinstance(expr, GpioReadExpr):
        fn = "analogRead" if expr.analog else "digitalRead"
        return f"{fn}({_pin_ref(expr.gpio, expr.pin_symbol)})"
    if isinstance(expr, MillisExpr):
        return "millis()"
    if isinstance(expr, LoopIndexExpr):
        return expr.var_name
    if isinstance(expr, RawCppExpr):
        return expr.code
    if isinstance(expr, UnaryExpr):
        return f"({expr.operator}{_emit_expr(expr.operand)})"
    if isinstance(expr, BinaryExpr):
        return f"({_emit_expr(expr.left)} {expr.operator} {_emit_expr(expr.right)})"
    return "0"


class _LineEmitter:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.source_map: dict[int, str] = {}

    def line(self, text: str = "", source_tag: str | None = None) -> None:
        self.lines.append(text)
        if source_tag is not None:
            self.source_map[len(self.lines)] = source_tag

    def render(self) -> str:
        return "\n".join(self.lines) + "\n"


def _emit_statements(
    emitter: _LineEmitter,
    stmts: list[StmtIR],
    indent: int = 1,
) -> None:
    pad = "  " * indent
    for stmt in stmts:
        tag = stmt.source.tag if stmt.source else None

        if isinstance(stmt, CommentStmt):
            emitter.line(f"{pad}// {stmt.text}", tag)

        elif isinstance(stmt, RawCppStmt):
            for subline in stmt.code.splitlines():
                emitter.line(f"{pad}{subline}", tag)

        elif isinstance(stmt, PinModeStmt):
            pin = _pin_ref(stmt.gpio, stmt.pin_symbol)
            emitter.line(f"{pad}pinMode({pin}, {stmt.arduino_mode});", tag)

        elif isinstance(stmt, DigitalWriteStmt):
            pin = _pin_ref(stmt.gpio, stmt.pin_symbol)
            if isinstance(stmt.level, LiteralExpr) and stmt.level.data_type == DataType.BOOL:
                lvl = "HIGH" if bool(stmt.level.value) else "LOW"
            else:
                lvl = f"({_emit_expr(stmt.level)} ? HIGH : LOW)"
            emitter.line(f"{pad}digitalWrite({pin}, {lvl});", tag)

        elif isinstance(stmt, PwmWriteStmt):
            pin = _pin_ref(stmt.gpio, stmt.pin_symbol)
            emitter.line(f"{pad}analogWrite({pin}, {_emit_expr(stmt.duty)});", tag)

        elif isinstance(stmt, DacWriteStmt):
            pin = _pin_ref(stmt.gpio, stmt.pin_symbol)
            emitter.line(f"{pad}dacWrite({pin}, {_emit_expr(stmt.value)});", tag)

        elif isinstance(stmt, DelayStmt):
            emitter.line(f"{pad}delay({_emit_expr(stmt.ms)});", tag)

        elif isinstance(stmt, SerialBeginStmt):
            emitter.line(f"{pad}Serial.begin({stmt.baud_rate});", tag)

        elif isinstance(stmt, SerialPrintStmt):
            fn = "Serial.println" if stmt.newline else "Serial.print"
            emitter.line(f"{pad}{fn}({_emit_expr(stmt.value)});", tag)

        elif isinstance(stmt, VarAssignStmt):
            emitter.line(f"{pad}{stmt.name} = {_emit_expr(stmt.value)};", tag)

        elif isinstance(stmt, IfElseStmt):
            emitter.line(f"{pad}if ({_emit_expr(stmt.condition)}) {{", tag)
            _emit_statements(emitter, stmt.then_body, indent + 1)
            if stmt.else_body:
                emitter.line(f"{pad}}} else {{", tag)
                _emit_statements(emitter, stmt.else_body, indent + 1)
            emitter.line(f"{pad}}}", tag)

        elif isinstance(stmt, RepeatStmt):
            emitter.line(
                f"{pad}for (int32_t {stmt.index_var} = 0; {stmt.index_var} < {_emit_expr(stmt.count)}; ++{stmt.index_var}) {{",
                tag,
            )
            _emit_statements(emitter, stmt.body, indent + 1)
            emitter.line(f"{pad}}}", tag)


def _emit_platformio_ini(ir: ProgramIR) -> GeneratedFile:
    env_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", ir.platformio_board)
    lines = [
        "; Gerado automaticamente pelo ESP Visual IDE",
        f"; Projeto: {ir.project_name}",
        f"; Placa: {ir.board_model} ({ir.board_id})",
        f"; MCU: {ir.mcu_model} ({ir.mcu_id})",
        "",
        f"[env:{env_name}]",
        f"platform = {ir.platformio_platform}",
        f"board = {ir.platformio_board}",
        f"framework = {ir.framework}",
        "monitor_speed = 115200",
    ]
    if ir.lib_deps:
        lines.append("lib_deps =")
        for dep in ir.lib_deps:
            lines.append(f"    {dep}")
    lines.append("")
    return GeneratedFile(path="platformio.ini", content="\n".join(lines))


def _emit_pins_header(ir: ProgramIR) -> GeneratedFile:
    lines = [
        "#pragma once",
        "#include <stdint.h>",
        "",
        "// Mapeamento de pinos gerado pelo ESP Visual IDE",
        f"// Placa: {ir.board_model} | MCU: {ir.mcu_model}",
        "",
    ]
    if not ir.pin_constants:
        lines.append("// Nenhum GPIO configurado neste projeto.")
    else:
        for p in ir.pin_constants:
            meta_parts = [f"GPIO{p.gpio}"]
            if p.physical_pin is not None:
                meta_parts.append(f"Pino físico P{p.physical_pin} ({p.silkscreen})")
            meta_parts.append(f"modo: {p.mode}")
            if p.notes:
                meta_parts.append(p.notes)
            lines.append(f"constexpr uint8_t {p.symbol} = {p.gpio}; // {' | '.join(meta_parts)}")
    lines.append("")
    return GeneratedFile(path="include/pins.h", content="\n".join(lines))


def _emit_main_cpp(ir: ProgramIR) -> GeneratedFile:
    em = _LineEmitter()
    em.line("// ===========================================================================")
    em.line(f"// ESP Visual IDE — Firmware C++ gerado automaticamente")
    em.line(f"// Projeto : {ir.project_name}")
    em.line(f"// Placa   : {ir.board_model} ({ir.board_id})")
    em.line(f"// MCU     : {ir.mcu_model} ({ir.mcu_id})")
    em.line("// ===========================================================================")
    em.line()
    for inc in ir.includes:
        em.line(f"#include {inc}")
    em.line('#include "pins.h"')
    em.line()
    em.line("// <<< USER_CODE_BEGIN:includes >>>")
    em.line("// <<< USER_CODE_END:includes >>>")
    em.line()

    if ir.global_declarations:
        em.line("// Instâncias de bibliotecas / módulos")
        for decl in ir.global_declarations:
            em.line(decl)
        em.line()

    if ir.variables:
        em.line("// Variáveis do projeto")
        for var in ir.variables:
            qualifier = "const " if var.is_const else ""
            c_type = _cpp_type(var.data_type)
            lit = _cpp_literal(var.data_type, var.initial_value)
            comment = f" // {var.notes}" if var.notes else ""
            em.line(f"{qualifier}{c_type} {var.name} = {lit};{comment}")
        em.line()

    if ir.functions:
        em.line("// Funções, eventos, timers e rotinas de interrupção")
        for fn in ir.functions:
            attr = "IRAM_ATTR " if fn.is_isr else ""
            em.line(f"{attr}void {fn.c_name}() {{")
            _emit_statements(em, fn.body, indent=1)
            em.line("}")
            em.line()

    em.line("// <<< USER_CODE_BEGIN:helpers >>>")
    em.line("// <<< USER_CODE_END:helpers >>>")
    em.line()

    em.line("void setup() {")
    _emit_statements(em, ir.setup_body, indent=1)
    em.line("  // <<< USER_CODE_BEGIN:setup_extra >>>")
    em.line("  // <<< USER_CODE_END:setup_extra >>>")
    em.line("}")
    em.line()

    em.line("void loop() {")
    _emit_statements(em, ir.loop_body, indent=1)
    em.line("  // <<< USER_CODE_BEGIN:loop_extra >>>")
    em.line("  // <<< USER_CODE_END:loop_extra >>>")
    em.line("}")

    return GeneratedFile(
        path="src/main.cpp",
        content=em.render(),
        source_block_map=em.source_map,
    )


def generate_cpp_project(ir: ProgramIR) -> CodegenResult:
    """Emit reproducible PlatformIO C++ project files from ProgramIR."""
    files = [
        _emit_main_cpp(ir),
        _emit_pins_header(ir),
        _emit_platformio_ini(ir),
    ]
    return CodegenResult(files=files, warnings=list(ir.warnings))


def merge_user_code_regions(existing_text: str, generated_text: str) -> str:
    """Preserve manual edits placed inside USER_CODE_BEGIN/END markers across regenerations."""
    preserved: dict[str, str] = {}
    for match in USER_REGION_PATTERN.finditer(existing_text):
        region_name = match.group(2)
        region_body = match.group(3)
        preserved[region_name] = region_body

    if not preserved:
        return generated_text

    def _replace(match: re.Match[str]) -> str:
        region_name = match.group(2)
        if region_name in preserved:
            return f"{match.group(1)}{preserved[region_name]}{match.group(4)}"
        return match.group(0)

    return USER_REGION_PATTERN.sub(_replace, generated_text)


def materialize_codegen_to_dir(result: CodegenResult, target_dir: Path) -> Path:
    """Write generated firmware files to disk while preserving USER_CODE blocks."""
    root = target_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    for gf in result.files:
        dest = root / gf.path
        dest.parent.mkdir(parents=True, exist_ok=True)
        content = gf.content
        if dest.is_file():
            existing = dest.read_text(encoding="utf-8")
            content = merge_user_code_regions(existing, content)
        dest.write_text(content, encoding="utf-8")
    return root


def export_platformio_zip_bytes(result: CodegenResult) -> bytes:
    """Package all generated PlatformIO files into an in-memory .zip archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for gf in result.files:
            zf.writestr(gf.path, gf.content.encode("utf-8"))
    return buf.getvalue()
