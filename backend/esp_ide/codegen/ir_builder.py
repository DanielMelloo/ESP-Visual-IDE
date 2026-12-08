"""Lowers a structured ProjectModel into canvas-independent ProgramIR."""

from __future__ import annotations

import json
import re

from esp_ide.adapters.registry import AdapterRegistry
from esp_ide.blocks.models import BlockNode, DataType, GraphEdge, PortKind
from esp_ide.codegen.ir import (
    BinaryExpr,
    CommentStmt,
    DacWriteStmt,
    DelayStmt,
    DigitalWriteStmt,
    ExprIR,
    FunctionIR,
    GpioReadExpr,
    IfElseStmt,
    LiteralExpr,
    LoopIndexExpr,
    MillisExpr,
    PinConstantIR,
    PinModeStmt,
    ProgramIR,
    PwmWriteStmt,
    RawCppExpr,
    RawCppStmt,
    RepeatStmt,
    SerialBeginStmt,
    SerialPrintStmt,
    SourceRef,
    StmtIR,
    UnaryExpr,
    VarAssignStmt,
    VariableDeclIR,
    VariableExpr,
)
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.models import BoardDefinition, McuDefinition
from esp_ide.project.models import GpioMode, GraphContainer, InitialState, ProjectModel, PullMode
from esp_ide.validation.graph_validator import get_board_onboard_led, resolve_node_gpio


def _sanitize_identifier(raw: str, prefix: str = "id") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", raw.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        return prefix
    if cleaned[0].isdigit():
        cleaned = f"{prefix}_{cleaned}"
    return cleaned


def _pin_symbol(gpio: int, alias: str) -> str:
    if alias.strip():
        return f"PIN_{_sanitize_identifier(alias, f'GPIO{gpio}').upper()}"
    return f"PIN_GPIO{gpio}"


def _gpio_mode_to_arduino(mode_str: str, pull: PullMode = PullMode.NONE) -> str | None:
    if mode_str == "digital_out" or mode_str == "pwm":
        return "OUTPUT"
    if mode_str == "digital_in_pullup":
        return "INPUT_PULLUP"
    if mode_str == "digital_in_pulldown":
        return "INPUT_PULLDOWN"
    if mode_str in {"digital_in", "adc", "interrupt", "touch"}:
        if pull == PullMode.PULL_UP:
            return "INPUT_PULLUP"
        if pull == PullMode.PULL_DOWN:
            return "INPUT_PULLDOWN"
        return "INPUT"
    return None


class _GraphLowerer:
    """Lowers a single GraphContainer into a linear/structured list of StmtIR."""

    def __init__(
        self,
        graph: GraphContainer,
        project: ProjectModel,
        pin_symbols: dict[int, str],
        warnings: list[str],
        board: BoardDefinition | None = None,
        adapter_registry: AdapterRegistry | None = None,
        extra_includes: list[str] | None = None,
        extra_lib_deps: list[str] | None = None,
        extra_globals: list[str] | None = None,
        auto_output_gpios: set[int] | None = None,
    ) -> None:
        self.graph = graph
        self.project = project
        self.pin_symbols = pin_symbols
        self.warnings = warnings
        self.board = board
        self.adapter_registry = adapter_registry
        self.extra_includes = extra_includes if extra_includes is not None else []
        self.extra_lib_deps = extra_lib_deps if extra_lib_deps is not None else []
        self.extra_globals = extra_globals if extra_globals is not None else []
        self.auto_output_gpios = auto_output_gpios if auto_output_gpios is not None else set()
        self.nodes_by_id: dict[str, BlockNode] = {n.id: n for n in graph.nodes}
        self.incoming: dict[tuple[str, str], list[GraphEdge]] = {}
        self.outgoing_exec: dict[tuple[str, str], str] = {}
        self.repeat_index_vars: dict[str, str] = {}
        self._repeat_counter = 0

        for edge in graph.edges:
            self.incoming.setdefault((edge.target_node, edge.target_port), []).append(edge)
            if edge.kind == PortKind.EXEC:
                self.outgoing_exec[(edge.source_node, edge.source_port)] = edge.target_node

    def lower_from_entry(self) -> list[StmtIR]:
        entry_nodes = [
            n for n in self.graph.nodes if n.type in {"entry.setup", "entry.loop"}
        ]
        if entry_nodes:
            first_next = self.outgoing_exec.get((entry_nodes[0].id, "exec_out"))
            if first_next is None:
                return []
            return self._lower_exec_chain(first_next, visited=set())

        # For custom functions/events/ISRs without an explicit entry node, start from root exec nodes
        roots = [
            n
            for n in self.graph.nodes
            if not any(
                e.target_node == n.id and e.kind == PortKind.EXEC for e in self.graph.edges
            )
            and any(e.source_node == n.id and e.kind == PortKind.EXEC for e in self.graph.edges)
        ]
        if not roots:
            # Fallback: single standalone exec-capable node
            exec_types = {
                "hardware.onboard_led_set",
                "gpio.configure",
                "gpio.digital_write",
                "gpio.pwm_write",
                "gpio.dac_write",
                "time.delay",
                "comm.serial_begin",
                "comm.serial_print",
                "data.var_set",
                "logic.if_else",
                "logic.repeat",
                "logic.call_function",
                "logic.cpp_block",
            }
            roots = [n for n in self.graph.nodes if n.type in exec_types]

        stmts: list[StmtIR] = []
        visited: set[str] = set()
        for root in roots:
            if root.id not in visited:
                stmts.extend(self._lower_exec_chain(root.id, visited))
        return stmts

    def _lower_exec_chain(self, start_node_id: str | None, visited: set[str]) -> list[StmtIR]:
        stmts: list[StmtIR] = []
        current_id = start_node_id
        while current_id is not None:
            if current_id in visited:
                self.warnings.append(
                    f"Ciclo de execução interrompido na geração de IR em '{self.graph.id}:{current_id}'."
                )
                break
            node = self.nodes_by_id.get(current_id)
            if node is None:
                break
            visited.add(current_id)

            src = SourceRef(graph_id=self.graph.id, node_id=node.id)
            if node.comment.strip():
                stmts.append(CommentStmt(text=node.comment.strip(), source=src))

            if node.type == "hardware.onboard_led_set":
                led = get_board_onboard_led(self.board)
                if led is not None and led.gpio is not None:
                    self.auto_output_gpios.add(led.gpio)
                    want_on = str(node.properties.get("state", "ON")).upper() == "ON"
                    state_expr = self._resolve_input_expr(
                        node.id,
                        "state",
                        fallback=LiteralExpr(
                            data_type=DataType.BOOL,
                            value=want_on,
                            source=src,
                        ),
                        eval_stack=set(),
                    )
                    if led.active_low:
                        if isinstance(state_expr, LiteralExpr) and state_expr.data_type == DataType.BOOL:
                            level_expr: ExprIR = LiteralExpr(
                                data_type=DataType.BOOL,
                                value=(not bool(state_expr.value)),
                                source=src,
                            )
                        else:
                            level_expr = UnaryExpr(operator="!", operand=state_expr, source=src)
                    else:
                        level_expr = state_expr
                    stmts.append(
                        DigitalWriteStmt(
                            gpio=led.gpio,
                            pin_symbol=self.pin_symbols.get(led.gpio),
                            level=level_expr,
                            source=src,
                        )
                    )
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "gpio.configure":
                gpio = resolve_node_gpio(node, self.graph, self.nodes_by_id, board=self.board)
                if gpio is not None:
                    mode_str = str(node.properties.get("mode", "digital_out"))
                    arduino_mode = _gpio_mode_to_arduino(mode_str) or "OUTPUT"
                    stmts.append(
                        PinModeStmt(
                            gpio=gpio,
                            pin_symbol=self.pin_symbols.get(gpio),
                            arduino_mode=arduino_mode,
                            source=src,
                        )
                    )
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "gpio.digital_write":
                gpio = resolve_node_gpio(node, self.graph, self.nodes_by_id, board=self.board)
                if gpio is not None:
                    level_expr = self._resolve_input_expr(
                        node.id,
                        "level",
                        fallback=LiteralExpr(
                            data_type=DataType.BOOL,
                            value=(str(node.properties.get("level", "HIGH")).upper() == "HIGH"),
                            source=src,
                        ),
                        eval_stack=set(),
                    )
                    stmts.append(
                        DigitalWriteStmt(
                            gpio=gpio,
                            pin_symbol=self.pin_symbols.get(gpio),
                            level=level_expr,
                            source=src,
                        )
                    )
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "gpio.pwm_write":
                gpio = resolve_node_gpio(node, self.graph, self.nodes_by_id, board=self.board)
                if gpio is not None:
                    duty_expr = self._resolve_input_expr(
                        node.id,
                        "duty",
                        fallback=LiteralExpr(
                            data_type=DataType.INT,
                            value=int(node.properties.get("duty", 128)),
                            source=src,
                        ),
                        eval_stack=set(),
                    )
                    cfg = self.project.get_gpio_config(gpio)
                    freq = int(
                        node.properties.get("frequency_hz")
                        or (cfg.pwm_frequency_hz if cfg and cfg.pwm_frequency_hz else 5000)
                    )
                    res_bits = int(cfg.pwm_resolution_bits) if cfg and cfg.pwm_resolution_bits else 8
                    stmts.append(
                        PwmWriteStmt(
                            gpio=gpio,
                            pin_symbol=self.pin_symbols.get(gpio),
                            duty=duty_expr,
                            frequency_hz=freq,
                            resolution_bits=res_bits,
                            source=src,
                        )
                    )
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "gpio.dac_write":
                gpio = resolve_node_gpio(node, self.graph, self.nodes_by_id, board=self.board)
                if gpio is not None:
                    val_expr = self._resolve_input_expr(
                        node.id,
                        "value",
                        fallback=LiteralExpr(
                            data_type=DataType.INT,
                            value=int(node.properties.get("value", 128)),
                            source=src,
                        ),
                        eval_stack=set(),
                    )
                    stmts.append(
                        DacWriteStmt(
                            gpio=gpio,
                            pin_symbol=self.pin_symbols.get(gpio),
                            value=val_expr,
                            source=src,
                        )
                    )
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "time.delay":
                ms_expr = self._resolve_input_expr(
                    node.id,
                    "ms",
                    fallback=LiteralExpr(
                        data_type=DataType.INT,
                        value=int(node.properties.get("ms", 500)),
                        source=src,
                    ),
                    eval_stack=set(),
                )
                stmts.append(DelayStmt(ms=ms_expr, source=src))
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "comm.serial_begin":
                baud = int(node.properties.get("baud_rate", 115200))
                stmts.append(SerialBeginStmt(baud_rate=baud, source=src))
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "comm.serial_print":
                msg_expr = self._resolve_input_expr(
                    node.id,
                    "message",
                    fallback=LiteralExpr(
                        data_type=DataType.STRING,
                        value=str(node.properties.get("text", "")),
                        source=src,
                    ),
                    eval_stack=set(),
                )
                stmts.append(
                    SerialPrintStmt(
                        value=msg_expr,
                        newline=bool(node.properties.get("newline", True)),
                        source=src,
                    )
                )
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "data.var_set":
                var_id = str(node.properties.get("variable_id", ""))
                var = self.project.get_variable(var_id)
                if var is not None:
                    val_expr = self._resolve_input_expr(
                        node.id,
                        "value",
                        fallback=LiteralExpr(
                            data_type=var.data_type,
                            value=var.initial_value,
                            source=src,
                        ),
                        eval_stack=set(),
                    )
                    stmts.append(VarAssignStmt(name=var.name, value=val_expr, source=src))
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "logic.if_else":
                cond_expr = self._resolve_input_expr(
                    node.id,
                    "condition",
                    fallback=LiteralExpr(data_type=DataType.BOOL, value=False, source=src),
                    eval_stack=set(),
                )
                true_next = self.outgoing_exec.get((node.id, "exec_true"))
                false_next = self.outgoing_exec.get((node.id, "exec_false"))
                then_body = self._lower_exec_chain(true_next, visited=set(visited))
                else_body = self._lower_exec_chain(false_next, visited=set(visited))
                stmts.append(
                    IfElseStmt(
                        condition=cond_expr,
                        then_body=then_body,
                        else_body=else_body,
                        source=src,
                    )
                )
                current_id = None

            elif node.type == "logic.repeat":
                self._repeat_counter += 1
                idx_var = f"_i_{self._repeat_counter}"
                self.repeat_index_vars[node.id] = idx_var
                count_expr = self._resolve_input_expr(
                    node.id,
                    "count",
                    fallback=LiteralExpr(
                        data_type=DataType.INT,
                        value=int(node.properties.get("count", 5)),
                        source=src,
                    ),
                    eval_stack=set(),
                )
                body_next = self.outgoing_exec.get((node.id, "exec_body"))
                body_stmts = self._lower_exec_chain(body_next, visited=set(visited))
                stmts.append(
                    RepeatStmt(
                        index_var=idx_var,
                        count=count_expr,
                        body=body_stmts,
                        source=src,
                    )
                )
                current_id = self.outgoing_exec.get((node.id, "exec_done"))

            elif node.type == "logic.call_function":
                fn_name = str(node.properties.get("function_name", "")).strip()
                args_str = str(node.properties.get("args", "")).strip()
                if fn_name:
                    stmts.append(RawCppStmt(code=f"{fn_name}({args_str});", source=src))
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            elif node.type == "logic.cpp_block":
                code = str(node.properties.get("code", "")).strip()
                if code:
                    stmts.append(RawCppStmt(code=code, source=src))
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

            else:
                # Check if this block comes from a registered LibraryAdapterDefinition
                binding = (
                    self.adapter_registry.get_block_binding(node.type)
                    if self.adapter_registry is not None
                    else None
                )
                if binding is not None:
                    adapter, blk_spec = binding
                    self._record_adapter_assets(adapter, blk_spec, node)
                    if blk_spec.cpp_stmt_template:
                        code = self._render_adapter_template(blk_spec.cpp_stmt_template, node)
                        stmts.append(RawCppStmt(code=code, source=src))
                current_id = self.outgoing_exec.get((node.id, "exec_out"))

        return stmts

    def _record_adapter_assets(self, adapter, blk_spec, node: BlockNode) -> None:
        for inc in adapter.includes:
            if inc not in self.extra_includes:
                self.extra_includes.append(inc)
        for dep in adapter.platformio_lib_deps:
            if dep not in self.extra_lib_deps:
                self.extra_lib_deps.append(dep)
        if blk_spec.global_decl_template:
            decl = self._render_adapter_template(blk_spec.global_decl_template, node)
            if decl not in self.extra_globals:
                self.extra_globals.append(decl)

    def _render_adapter_template(self, template: str, node: BlockNode) -> str:
        gpio = resolve_node_gpio(node, self.graph, self.nodes_by_id, board=self.board)
        ctx: dict[str, object] = {
            "gpio": gpio if gpio is not None else 0,
            "pin": self.pin_symbols.get(gpio, str(gpio)) if gpio is not None else "0",
        }
        for key, val in node.properties.items():
            ctx[key] = val
            ctx[f"{key}_str"] = json.dumps(str(val), ensure_ascii=False)
        try:
            return template.format(**ctx)
        except Exception:  # noqa: BLE001
            return template

    def _resolve_input_expr(
        self,
        target_node_id: str,
        target_port_id: str,
        fallback: ExprIR,
        eval_stack: set[str],
    ) -> ExprIR:
        edges = self.incoming.get((target_node_id, target_port_id), [])
        data_edges = [e for e in edges if e.kind == PortKind.DATA]
        if not data_edges:
            return fallback
        edge = data_edges[0]
        return self._eval_output_expr(edge.source_node, edge.source_port, eval_stack) or fallback

    def _eval_output_expr(
        self, node_id: str, port_id: str, eval_stack: set[str]
    ) -> ExprIR | None:
        if node_id in eval_stack:
            return None
        node = self.nodes_by_id.get(node_id)
        if node is None:
            return None
        next_stack = eval_stack | {node_id}
        src = SourceRef(graph_id=self.graph.id, node_id=node.id)

        if node.type == "data.const_number":
            as_int = bool(node.properties.get("as_int", True))
            raw = node.properties.get("value", 0)
            return LiteralExpr(
                data_type=DataType.INT if as_int else DataType.FLOAT,
                value=int(raw) if as_int else float(raw),
                source=src,
            )

        if node.type == "data.const_bool":
            return LiteralExpr(
                data_type=DataType.BOOL,
                value=bool(node.properties.get("value", False)),
                source=src,
            )

        if node.type == "data.const_string":
            return LiteralExpr(
                data_type=DataType.STRING,
                value=str(node.properties.get("value", "")),
                source=src,
            )

        if node.type == "data.var_get":
            var = self.project.get_variable(str(node.properties.get("variable_id", "")))
            if var is not None:
                return VariableExpr(name=var.name, data_type=var.data_type, source=src)
            return None

        if node.type == "gpio.digital_read":
            gpio = resolve_node_gpio(node, self.graph, self.nodes_by_id, board=self.board)
            if gpio is not None:
                return GpioReadExpr(
                    gpio=gpio,
                    pin_symbol=self.pin_symbols.get(gpio),
                    analog=False,
                    source=src,
                )
            return None

        if node.type == "gpio.analog_read":
            gpio = resolve_node_gpio(node, self.graph, self.nodes_by_id, board=self.board)
            if gpio is not None:
                return GpioReadExpr(
                    gpio=gpio,
                    pin_symbol=self.pin_symbols.get(gpio),
                    analog=True,
                    source=src,
                )
            return None

        if node.type == "time.millis":
            return MillisExpr(source=src)

        if node.type == "logic.compare":
            op = str(node.properties.get("operator", "=="))
            left = self._resolve_input_expr(
                node.id,
                "a",
                LiteralExpr(data_type=DataType.INT, value=0, source=src),
                next_stack,
            )
            right = self._resolve_input_expr(
                node.id,
                "b",
                LiteralExpr(
                    data_type=DataType.FLOAT,
                    value=float(node.properties.get("b_literal", 0)),
                    source=src,
                ),
                next_stack,
            )
            return BinaryExpr(operator=op, left=left, right=right, source=src)

        if node.type == "logic.boolean_op":
            op_map = {"AND": "&&", "OR": "||", "XOR": "^"}
            raw_op = str(node.properties.get("operator", "AND")).upper()
            left = self._resolve_input_expr(
                node.id,
                "a",
                LiteralExpr(data_type=DataType.BOOL, value=False, source=src),
                next_stack,
            )
            if raw_op == "NOT":
                return UnaryExpr(operator="!", operand=left, source=src)
            right = self._resolve_input_expr(
                node.id,
                "b",
                LiteralExpr(data_type=DataType.BOOL, value=False, source=src),
                next_stack,
            )
            return BinaryExpr(
                operator=op_map.get(raw_op, "&&"), left=left, right=right, source=src
            )

        if node.type == "data.math":
            op = str(node.properties.get("operator", "+"))
            left = self._resolve_input_expr(
                node.id,
                "a",
                LiteralExpr(data_type=DataType.INT, value=0, source=src),
                next_stack,
            )
            right = self._resolve_input_expr(
                node.id,
                "b",
                LiteralExpr(
                    data_type=DataType.FLOAT,
                    value=float(node.properties.get("b_literal", 1)),
                    source=src,
                ),
                next_stack,
            )
            return BinaryExpr(operator=op, left=left, right=right, source=src)

        if node.type == "logic.repeat" and port_id == "index":
            idx_var = self.repeat_index_vars.get(node.id, "_i_1")
            return LoopIndexExpr(var_name=idx_var, source=src)

        if self.adapter_registry is not None:
            binding = self.adapter_registry.get_block_binding(node.type)
            if binding is not None:
                adapter, blk_spec = binding
                self._record_adapter_assets(adapter, blk_spec, node)
                if blk_spec.cpp_expr_template:
                    code = self._render_adapter_template(blk_spec.cpp_expr_template, node)
                    return RawCppExpr(code=code, source=src)

        return None


def build_program_ir(
    project: ProjectModel,
    board: BoardDefinition | None,
    mcu: McuDefinition | None,
    component_registry: ComponentRegistry | None = None,
    adapter_registry: AdapterRegistry | None = None,
) -> ProgramIR:
    """Compile a structured ProjectModel into canvas-independent ProgramIR."""
    warnings: list[str] = []

    pio_platform = "espressif32"
    pio_board = "esp32doit-devkit-v1"
    if board is not None:
        for fw in board.frameworks:
            if fw.framework == project.board.framework:
                pio_platform = fw.platformio_platform
                pio_board = fw.platformio_board
                break

    # Build PinConstantIR list for all configured or referenced GPIOs
    onboard_led = get_board_onboard_led(board)
    pin_constants: list[PinConstantIR] = []
    pin_symbols: dict[int, str] = {}
    for gpio_key in sorted(project.gpios.keys(), key=lambda k: int(k)):
        cfg = project.gpios[gpio_key]
        if cfg.mode == GpioMode.UNASSIGNED and not cfg.block_ids and not cfg.alias:
            continue
        if not cfg.alias and onboard_led is not None and onboard_led.gpio == cfg.gpio:
            sym = "PIN_LED_ONBOARD"
        else:
            sym = _pin_symbol(cfg.gpio, cfg.alias)
        pin_symbols[cfg.gpio] = sym
        phys = board.get_physical_pin_for_gpio(cfg.gpio) if board is not None else None
        pin_constants.append(
            PinConstantIR(
                gpio=cfg.gpio,
                symbol=sym,
                physical_pin=phys.physical_pin if phys else None,
                silkscreen=phys.label if phys else None,
                mode=cfg.mode.value,
                initial_state=cfg.initial_state.value,
                pull=cfg.pull.value,
                notes=cfg.notes,
            )
        )

    variables = [
        VariableDeclIR(
            id=v.id,
            name=v.name,
            data_type=v.data_type,
            initial_value=v.initial_value,
            is_const=v.is_const,
            notes=v.notes,
        )
        for v in project.variables
    ]

    extra_includes: list[str] = ["<Arduino.h>"]
    extra_lib_deps: list[str] = []
    extra_globals: list[str] = []
    auto_output_gpios: set[int] = set()

    # Ensure onboard LED pin has a clean symbol if used by onboard_led blocks
    onboard_led = get_board_onboard_led(board)
    if onboard_led is not None and onboard_led.gpio is not None and onboard_led.gpio not in pin_symbols:
        uses_onboard = any(
            n.type in {"hardware.onboard_led_set", "hardware.onboard_led_ref"}
            for g in project.all_graphs()
            for n in g.nodes
        )
        if uses_onboard:
            sym = "PIN_LED_ONBOARD"
            pin_symbols[onboard_led.gpio] = sym
            phys = board.get_physical_pin_for_gpio(onboard_led.gpio) if board is not None else None
            pin_constants.append(
                PinConstantIR(
                    gpio=onboard_led.gpio,
                    symbol=sym,
                    physical_pin=phys.physical_pin if phys else None,
                    silkscreen=phys.label if phys else None,
                    mode="digital_out",
                    initial_state="low",
                    pull="none",
                    notes=onboard_led.name,
                )
            )

    # Lower Setup & Loop graphs
    setup_lowerer = _GraphLowerer(
        project.graphs.setup,
        project,
        pin_symbols,
        warnings,
        board=board,
        adapter_registry=adapter_registry,
        extra_includes=extra_includes,
        extra_lib_deps=extra_lib_deps,
        extra_globals=extra_globals,
        auto_output_gpios=auto_output_gpios,
    )
    explicit_setup_stmts = setup_lowerer.lower_from_entry()

    loop_lowerer = _GraphLowerer(
        project.graphs.loop,
        project,
        pin_symbols,
        warnings,
        board=board,
        adapter_registry=adapter_registry,
        extra_includes=extra_includes,
        extra_lib_deps=extra_lib_deps,
        extra_globals=extra_globals,
        auto_output_gpios=auto_output_gpios,
    )
    loop_body = loop_lowerer.lower_from_entry()

    # Auto-emit pinMode + initial digitalWrite for configured project GPIOs & onboard LED not explicitly configured in Setup
    configured_in_setup = {
        stmt.gpio for stmt in explicit_setup_stmts if isinstance(stmt, PinModeStmt)
    }
    auto_setup_stmts: list[StmtIR] = []
    for gpio_key in sorted(project.gpios.keys(), key=lambda k: int(k)):
        cfg = project.gpios[gpio_key]
        if cfg.mode == GpioMode.UNASSIGNED or cfg.gpio in configured_in_setup:
            continue
        arduino_mode = _gpio_mode_to_arduino(cfg.mode.value, cfg.pull)
        if arduino_mode is not None:
            auto_setup_stmts.append(
                PinModeStmt(
                    gpio=cfg.gpio,
                    pin_symbol=pin_symbols.get(cfg.gpio),
                    arduino_mode=arduino_mode,
                    source=None,
                )
            )
            configured_in_setup.add(cfg.gpio)
            if cfg.mode == GpioMode.DIGITAL_OUT and cfg.initial_state != InitialState.FLOATING:
                auto_setup_stmts.append(
                    DigitalWriteStmt(
                        gpio=cfg.gpio,
                        pin_symbol=pin_symbols.get(cfg.gpio),
                        level=LiteralExpr(
                            data_type=DataType.BOOL,
                            value=(cfg.initial_state == InitialState.HIGH),
                        ),
                        source=None,
                    )
                )

    for gnum in sorted(auto_output_gpios):
        if gnum not in configured_in_setup:
            auto_setup_stmts.append(
                PinModeStmt(
                    gpio=gnum,
                    pin_symbol=pin_symbols.get(gnum),
                    arduino_mode="OUTPUT",
                    source=None,
                )
            )

    setup_body = [*auto_setup_stmts, *explicit_setup_stmts]

    # Lower custom graphs (events, interrupts, timers, functions)
    functions: list[FunctionIR] = []
    for extra in [
        *project.graphs.functions,
        *project.graphs.events,
        *project.graphs.timers,
        *project.graphs.interrupts,
    ]:
        lowerer = _GraphLowerer(
            extra,
            project,
            pin_symbols,
            warnings,
            board=board,
            adapter_registry=adapter_registry,
            extra_includes=extra_includes,
            extra_lib_deps=extra_lib_deps,
            extra_globals=extra_globals,
            auto_output_gpios=auto_output_gpios,
        )
        c_name = _sanitize_identifier(extra.name, prefix=extra.kind)
        functions.append(
            FunctionIR(
                id=extra.id,
                name=extra.name,
                c_name=c_name,
                kind=extra.kind,
                is_isr=(extra.kind == "interrupt"),
                body=lowerer.lower_from_entry(),
            )
        )

    lib_deps: list[str] = list(extra_lib_deps)
    if component_registry is not None:
        for inst in project.components:
            cdef = component_registry.get_component(inst.component_id)
            if cdef is not None:
                for lib in cdef.required_libraries:
                    if lib not in lib_deps:
                        lib_deps.append(lib)

    return ProgramIR(
        project_name=project.metadata.name,
        board_id=project.board.board_id,
        board_model=board.model if board else project.board.board_id,
        mcu_id=project.board.mcu_id,
        mcu_model=mcu.model if mcu else project.board.mcu_id,
        framework=project.board.framework,
        platformio_platform=pio_platform,
        platformio_board=pio_board,
        lib_deps=lib_deps,
        includes=extra_includes,
        global_declarations=extra_globals,
        pin_constants=pin_constants,
        variables=variables,
        functions=functions,
        setup_body=setup_body,
        loop_body=loop_body,
        warnings=warnings,
    )
