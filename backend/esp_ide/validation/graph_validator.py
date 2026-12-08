"""Graph, connection-type, cycle, variable, and GPIO-compatibility validation (PRD Section 7)."""

from __future__ import annotations

from collections import defaultdict, deque

from esp_ide.blocks.catalog import BlockCatalog, DEFAULT_BLOCK_CATALOG
from esp_ide.blocks.models import (
    BlockDefinition,
    BlockNode,
    DataType,
    GraphEdge,
    PortDirection,
    PortKind,
)
from esp_ide.hardware.models import (
    BoardDefinition,
    GpioCapability,
    GpioRestriction,
    McuDefinition,
)
from esp_ide.project.models import GpioMode, GraphContainer, ProjectModel
from esp_ide.validation.models import Diagnostic, DiagnosticSeverity


def is_data_type_compatible(source: DataType | None, target: DataType | None) -> bool:
    """Strict data-type compatibility matrix: int widens to float, ANY accepts/yields any."""
    if source is None or target is None:
        return True
    if source == DataType.ANY or target == DataType.ANY:
        return True
    if source == target:
        return True
    # Safe numeric widening: int -> float
    if source == DataType.INT and target == DataType.FLOAT:
        return True
    return False


def get_board_onboard_led(board: BoardDefinition | None):
    """Return the first onboard LED component defined on the board, if any."""
    if board is None:
        return None
    for comp in board.onboard_components:
        if comp.kind == "led" and comp.gpio is not None:
            return comp
    return None


def resolve_node_gpio(
    node: BlockNode,
    graph: GraphContainer,
    nodes_by_id: dict[str, BlockNode],
    board: BoardDefinition | None = None,
) -> int | None:
    """Resolve the GPIO referenced by a block either via an incoming gpio_ref edge, onboard LED, or fallback property."""
    if node.type in {"hardware.onboard_led_ref", "hardware.onboard_led_set"}:
        led = get_board_onboard_led(board)
        return led.gpio if led is not None else None

    for edge in graph.edges:
        if edge.target_node == node.id and edge.target_port == "gpio" and edge.kind == PortKind.GPIO_REF:
            src_node = nodes_by_id.get(edge.source_node)
            if src_node is not None and src_node.type == "hardware.onboard_led_ref":
                led = get_board_onboard_led(board)
                return led.gpio if led is not None else None
            if src_node is not None and src_node.type == "hardware.gpio_ref":
                raw = src_node.properties.get("gpio")
                if raw is not None and str(raw) != "":
                    try:
                        return int(raw)
                    except (TypeError, ValueError):
                        return None
    raw_prop = node.properties.get("gpio")
    if raw_prop is not None and str(raw_prop) != "":
        try:
            return int(raw_prop)
        except (TypeError, ValueError):
            return None
    return None


def sync_gpio_block_references(
    project: ProjectModel, board: BoardDefinition | None = None
) -> None:
    """Keep GpioConfig.block_ids synchronized with all graph blocks referencing each GPIO."""
    refs: dict[int, list[str]] = defaultdict(list)
    for graph in project.all_graphs():
        nodes_by_id = {n.id: n for n in graph.nodes}
        for node in graph.nodes:
            gpio_num = resolve_node_gpio(node, graph, nodes_by_id, board=board)
            if gpio_num is not None:
                ref_tag = f"{graph.id}:{node.id}"
                if ref_tag not in refs[gpio_num]:
                    refs[gpio_num].append(ref_tag)

    for key, cfg in project.gpios.items():
        cfg.block_ids = refs.get(int(key), [])


def _resolve_port_data_type(
    node: BlockNode,
    block_def: BlockDefinition,
    port_id: str,
    project: ProjectModel,
) -> DataType | None:
    port = block_def.get_port(port_id)
    if port is None:
        return None
    # Dynamic type resolution for variable get/set blocks and numeric constants
    if node.type in {"data.var_get", "data.var_set"} and port_id == "value":
        var_id = node.properties.get("variable_id")
        if var_id:
            var = project.get_variable(str(var_id))
            if var is not None:
                return var.data_type
    if node.type == "data.const_number" and port_id == "value":
        return DataType.INT if node.properties.get("as_int", True) else DataType.FLOAT
    return port.data_type


def validate_graphs(
    project: ProjectModel,
    board: BoardDefinition | None,
    mcu: McuDefinition | None,
    catalog: BlockCatalog = DEFAULT_BLOCK_CATALOG,
) -> list[Diagnostic]:
    """Validate all project graphs: ports, types, cycles, completeness, ISR safety, and GPIO support."""
    diagnostics: list[Diagnostic] = []
    sync_gpio_block_references(project, board=board)

    for graph in project.all_graphs():
        diagnostics.extend(_validate_single_graph(graph, project, board, mcu, catalog))

    return diagnostics


def _validate_single_graph(
    graph: GraphContainer,
    project: ProjectModel,
    board: BoardDefinition | None,
    mcu: McuDefinition | None,
    catalog: BlockCatalog,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    nodes_by_id: dict[str, BlockNode] = {}
    defs_by_node_id: dict[str, BlockDefinition] = {}

    # 1. Node existence & catalog lookup
    type_counts: dict[str, int] = defaultdict(int)
    for node in graph.nodes:
        if node.id in nodes_by_id:
            diags.append(
                Diagnostic(
                    code="ERR_BLOCK_DUPLICATE_ID",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"ID de bloco duplicado '{node.id}' no grafo '{graph.name}'.",
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )
            continue
        nodes_by_id[node.id] = node
        type_counts[node.type] += 1

        bdef = catalog.get(node.type)
        if bdef is None:
            diags.append(
                Diagnostic(
                    code="ERR_BLOCK_UNKNOWN_TYPE",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Tipo de bloco desconhecido '{node.type}' no grafo '{graph.name}'.",
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )
            continue
        defs_by_node_id[node.id] = bdef

        if graph.kind not in bdef.allowed_graphs:
            diags.append(
                Diagnostic(
                    code="ERR_BLOCK_WRONG_GRAPH",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Bloco '{bdef.title}' não é permitido na área '{graph.name}'.",
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )

        if bdef.singleton_in_graph and type_counts[node.type] > 1:
            diags.append(
                Diagnostic(
                    code="ERR_BLOCK_SINGLETON",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"O grafo '{graph.name}' permite apenas um bloco '{bdef.title}'.",
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )

        if graph.kind == "interrupt" and not bdef.isr_safe:
            diags.append(
                Diagnostic(
                    code="WARN_BLOCK_UNSAFE_IN_ISR",
                    severity=DiagnosticSeverity.WARNING,
                    message=f"Bloco '{bdef.title}' não é seguro em contexto de interrupção (ISR).",
                    suggestion="Evite delay() ou Serial dentro de interrupções; use uma flag booleana e processe no Loop.",
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )

    # 2. Edge & typed port validation
    incoming_by_port: dict[tuple[str, str], list[GraphEdge]] = defaultdict(list)
    outgoing_by_port: dict[tuple[str, str], list[GraphEdge]] = defaultdict(list)
    data_adj: dict[str, set[str]] = defaultdict(set)
    exec_adj: dict[str, set[str]] = defaultdict(set)

    for edge in graph.edges:
        src_node = nodes_by_id.get(edge.source_node)
        tgt_node = nodes_by_id.get(edge.target_node)
        if src_node is None or tgt_node is None:
            diags.append(
                Diagnostic(
                    code="ERR_EDGE_MISSING_NODE",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Conexão '{edge.id}' aponta para um bloco inexistente no grafo '{graph.name}'.",
                    graph_id=graph.id,
                    edge_id=edge.id,
                    target_kind="edge",
                    target_id=edge.id,
                )
            )
            continue

        if edge.source_node == edge.target_node:
            diags.append(
                Diagnostic(
                    code="ERR_EDGE_SELF_LOOP",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Bloco '{src_node.id}' não pode se conectar a si mesmo.",
                    graph_id=graph.id,
                    node_id=src_node.id,
                    edge_id=edge.id,
                    target_kind="edge",
                    target_id=edge.id,
                )
            )
            continue

        src_def = defs_by_node_id.get(src_node.id)
        tgt_def = defs_by_node_id.get(tgt_node.id)
        if src_def is None or tgt_def is None:
            continue

        src_port = src_def.get_port(edge.source_port)
        tgt_port = tgt_def.get_port(edge.target_port)

        if src_port is None or tgt_port is None:
            diags.append(
                Diagnostic(
                    code="ERR_EDGE_MISSING_PORT",
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"Conexão '{edge.id}' usa porta inexistente "
                        f"({edge.source_node}.{edge.source_port} → {edge.target_node}.{edge.target_port})."
                    ),
                    graph_id=graph.id,
                    edge_id=edge.id,
                    target_kind="edge",
                    target_id=edge.id,
                )
            )
            continue

        if src_port.direction != PortDirection.OUTPUT or tgt_port.direction != PortDirection.INPUT:
            diags.append(
                Diagnostic(
                    code="ERR_EDGE_INVALID_DIRECTION",
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"Conexão inválida: só é permitido conectar portas de saída a portas de entrada "
                        f"({src_def.title}.{src_port.label} → {tgt_def.title}.{tgt_port.label})."
                    ),
                    graph_id=graph.id,
                    edge_id=edge.id,
                    target_kind="edge",
                    target_id=edge.id,
                )
            )
            continue

        if src_port.kind != tgt_port.kind or edge.kind != src_port.kind:
            diags.append(
                Diagnostic(
                    code="ERR_EDGE_KIND_MISMATCH",
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"Tipos de conexão incompatíveis: '{src_port.kind.value}' ({src_def.title}) "
                        f"não pode conectar em '{tgt_port.kind.value}' ({tgt_def.title})."
                    ),
                    suggestion="Conecte apenas portas do mesmo tipo (exec ↔ exec, data ↔ data, gpio_ref ↔ gpio_ref).",
                    graph_id=graph.id,
                    node_id=tgt_node.id,
                    edge_id=edge.id,
                    target_kind="edge",
                    target_id=edge.id,
                )
            )
            continue

        if src_port.kind == PortKind.DATA:
            src_dt = _resolve_port_data_type(src_node, src_def, src_port.id, project)
            tgt_dt = _resolve_port_data_type(tgt_node, tgt_def, tgt_port.id, project)
            if not is_data_type_compatible(src_dt, tgt_dt):
                diags.append(
                    Diagnostic(
                        code="ERR_EDGE_TYPE_MISMATCH",
                        severity=DiagnosticSeverity.ERROR,
                        message=(
                            f"Tipo de dado incompatível: '{src_dt.value if src_dt else '?'}' "
                            f"({src_def.title}) não é aceito pela entrada '{tgt_port.label}' "
                            f"('{tgt_dt.value if tgt_dt else '?'}') em '{tgt_def.title}'."
                        ),
                        graph_id=graph.id,
                        node_id=tgt_node.id,
                        edge_id=edge.id,
                        target_kind="edge",
                        target_id=edge.id,
                    )
                )
            data_adj[src_node.id].add(tgt_node.id)
        elif src_port.kind == PortKind.EXEC:
            exec_adj[src_node.id].add(tgt_node.id)

        incoming_by_port[(tgt_node.id, tgt_port.id)].append(edge)
        outgoing_by_port[(src_node.id, src_port.id)].append(edge)

    # Check port multiplicity violations
    for (node_id, port_id), edges in incoming_by_port.items():
        bdef = defs_by_node_id.get(node_id)
        if bdef is None:
            continue
        port = bdef.get_port(port_id)
        if port and not port.multiple and len(edges) > 1:
            diags.append(
                Diagnostic(
                    code="ERR_PORT_MULTIPLE_INPUTS",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Entrada '{port.label}' do bloco '{bdef.title}' aceita apenas 1 conexão.",
                    graph_id=graph.id,
                    node_id=node_id,
                    target_kind="block",
                    target_id=node_id,
                )
            )

    for (node_id, port_id), edges in outgoing_by_port.items():
        bdef = defs_by_node_id.get(node_id)
        if bdef is None:
            continue
        port = bdef.get_port(port_id)
        if port and not port.multiple and len(edges) > 1:
            diags.append(
                Diagnostic(
                    code="ERR_PORT_MULTIPLE_OUTPUTS",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Saída de execução '{port.label}' do bloco '{bdef.title}' só pode seguir para 1 próximo bloco.",
                    graph_id=graph.id,
                    node_id=node_id,
                    target_kind="block",
                    target_id=node_id,
                )
            )

    # 3. Data dependency cycle detection (DAG check)
    cycle_nodes = _find_cycle_nodes(data_adj)
    for nid in sorted(cycle_nodes):
        bdef = defs_by_node_id.get(nid)
        diags.append(
            Diagnostic(
                code="ERR_GRAPH_DATA_CYCLE",
                severity=DiagnosticSeverity.ERROR,
                message=(
                    f"Ciclo inválido de fluxo de dados envolvendo o bloco "
                    f"'{bdef.title if bdef else nid}' no grafo '{graph.name}'."
                ),
                suggestion="Quebre a dependência circular usando uma variável de projeto.",
                graph_id=graph.id,
                node_id=nid,
                target_kind="block",
                target_id=nid,
            )
        )

    # 4. Exec cycle detection (warning — loops should use logic.repeat or void loop())
    exec_cycle_nodes = _find_cycle_nodes(exec_adj)
    for nid in sorted(exec_cycle_nodes):
        bdef = defs_by_node_id.get(nid)
        diags.append(
            Diagnostic(
                code="WARN_GRAPH_EXEC_CYCLE",
                severity=DiagnosticSeverity.WARNING,
                message=(
                    f"Ciclo direto no fluxo de execução envolvendo '{bdef.title if bdef else nid}' "
                    f"no grafo '{graph.name}'."
                ),
                suggestion="Prefira usar o bloco 'Repetir N vezes' ou a área Loop para evitar travamentos.",
                graph_id=graph.id,
                node_id=nid,
                target_kind="block",
                target_id=nid,
            )
        )

    # 5. Reachability from entry node in Setup/Loop
    entry_ids = [n.id for n in graph.nodes if n.type in {"entry.setup", "entry.loop"}]
    reachable: set[str] = set()
    if entry_ids:
        queue = deque(entry_ids)
        reachable.update(entry_ids)
        while queue:
            cur = queue.popleft()
            for nxt in exec_adj.get(cur, ()):
                if nxt not in reachable:
                    reachable.add(nxt)
                    queue.append(nxt)

    # 6. Per-node completeness, variable lookup, and GPIO hardware compatibility!
    for node in graph.nodes:
        bdef = defs_by_node_id.get(node.id)
        if bdef is None:
            continue

        # Required input ports
        for port in bdef.ports:
            if port.direction == PortDirection.INPUT and port.required:
                if not incoming_by_port.get((node.id, port.id)):
                    diags.append(
                        Diagnostic(
                            code="ERR_BLOCK_INCOMPLETE_INPUT",
                            severity=DiagnosticSeverity.ERROR,
                            message=(
                                f"Bloco '{bdef.title}' está incompleto: entrada obrigatória "
                                f"'{port.label}' não conectada."
                            ),
                            graph_id=graph.id,
                            node_id=node.id,
                            target_kind="block",
                            target_id=node.id,
                        )
                    )

        # Unreachable execution block warning
        has_exec_in = any(
            p.direction == PortDirection.INPUT and p.kind == PortKind.EXEC for p in bdef.ports
        )
        if entry_ids and has_exec_in and node.id not in reachable:
            diags.append(
                Diagnostic(
                    code="WARN_BLOCK_UNREACHABLE",
                    severity=DiagnosticSeverity.WARNING,
                    message=(
                        f"Bloco '{bdef.title}' no grafo '{graph.name}' não está conectado ao fluxo principal."
                    ),
                    suggestion="Conecte a porta de execução (Exec) para que este bloco seja executado no firmware.",
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )

        # Variable reference checks
        if node.type in {"data.var_get", "data.var_set"}:
            var_id = node.properties.get("variable_id")
            if not var_id:
                diags.append(
                    Diagnostic(
                        code="ERR_BLOCK_MISSING_VARIABLE",
                        severity=DiagnosticSeverity.ERROR,
                        message=f"Bloco '{bdef.title}' precisa selecionar uma variável do projeto.",
                        graph_id=graph.id,
                        node_id=node.id,
                        target_kind="block",
                        target_id=node.id,
                    )
                )
            else:
                var = project.get_variable(str(var_id))
                if var is None:
                    diags.append(
                        Diagnostic(
                            code="ERR_BLOCK_UNKNOWN_VARIABLE",
                            severity=DiagnosticSeverity.ERROR,
                            message=f"Bloco '{bdef.title}' referencia a variável inexistente '{var_id}'.",
                            graph_id=graph.id,
                            node_id=node.id,
                            target_kind="block",
                            target_id=node.id,
                        )
                    )
                elif node.type == "data.var_set" and var.is_const:
                    diags.append(
                        Diagnostic(
                            code="ERR_VAR_CONST_WRITE",
                            severity=DiagnosticSeverity.ERROR,
                            message=f"Não é permitido alterar a variável constante '{var.name}'.",
                            graph_id=graph.id,
                            node_id=node.id,
                            target_kind="block",
                            target_id=node.id,
                        )
                    )

        # GPIO reference & hardware capability checks
        uses_gpio = (
            node.type in {"hardware.gpio_ref", "hardware.onboard_led_ref", "hardware.onboard_led_set"}
            or any(p.kind == PortKind.GPIO_REF and p.direction == PortDirection.INPUT for p in bdef.ports)
        )
        if uses_gpio:
            gpio_num = resolve_node_gpio(node, graph, nodes_by_id, board=board)
            if gpio_num is None:
                if node.type in {"hardware.onboard_led_ref", "hardware.onboard_led_set"}:
                    diags.append(
                        Diagnostic(
                            code="ERR_BOARD_NO_ONBOARD_LED",
                            severity=DiagnosticSeverity.ERROR,
                            message=(
                                f"A placa selecionada ({board.model if board else 'desconhecida'}) "
                                "não possui LED interno (onboard) catalogado."
                            ),
                            suggestion="Use um bloco 'Referência de GPIO' para um LED externo.",
                            graph_id=graph.id,
                            node_id=node.id,
                            target_kind="block",
                            target_id=node.id,
                        )
                    )
                else:
                    diags.append(
                        Diagnostic(
                            code="ERR_BLOCK_MISSING_GPIO",
                            severity=DiagnosticSeverity.ERROR,
                            message=f"Bloco '{bdef.title}' não possui um GPIO conectado ou selecionado.",
                            suggestion="Conecte um bloco 'Referência de GPIO' ou selecione um GPIO no Inspector.",
                            graph_id=graph.id,
                            node_id=node.id,
                            target_kind="block",
                            target_id=node.id,
                        )
                    )
            else:
                diags.extend(
                    _validate_block_gpio_compatibility(
                        node, bdef, gpio_num, graph, project, board, mcu
                    )
                )

    return diags


def _validate_block_gpio_compatibility(
    node: BlockNode,
    bdef: BlockDefinition,
    gpio_num: int,
    graph: GraphContainer,
    project: ProjectModel,
    board: BoardDefinition | None,
    mcu: McuDefinition | None,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    if board is None or mcu is None:
        return diags

    spec = mcu.get_gpio(gpio_num)
    if spec is None:
        diags.append(
            Diagnostic(
                code="ERR_BLOCK_GPIO_INVALID",
                severity=DiagnosticSeverity.ERROR,
                message=f"Bloco '{bdef.title}' referencia GPIO{gpio_num}, inexistente no {mcu.model}.",
                gpio=gpio_num,
                graph_id=graph.id,
                node_id=node.id,
                target_kind="block",
                target_id=node.id,
            )
        )
        return diags

    if gpio_num not in board.exposed_gpios():
        diags.append(
            Diagnostic(
                code="ERR_BLOCK_GPIO_NOT_EXPOSED",
                severity=DiagnosticSeverity.ERROR,
                message=f"Bloco '{bdef.title}' usa GPIO{gpio_num}, que não está exposto na placa {board.model}.",
                gpio=gpio_num,
                graph_id=graph.id,
                node_id=node.id,
                target_kind="block",
                target_id=node.id,
            )
        )

    restrictions = set(spec.restrictions)
    capabilities = set(spec.capabilities)

    if GpioRestriction.FLASH_RESERVED in restrictions or gpio_num in board.reserved_gpios:
        diags.append(
            Diagnostic(
                code="ERR_BLOCK_GPIO_FLASH_RESERVED",
                severity=DiagnosticSeverity.ERROR,
                message=f"Bloco '{bdef.title}' tenta usar GPIO{gpio_num}, reservado para a Flash SPI.",
                gpio=gpio_num,
                graph_id=graph.id,
                node_id=node.id,
                target_kind="block",
                target_id=node.id,
            )
        )

    req_cap = bdef.required_gpio_capability
    if req_cap == "digital_out" and GpioCapability.DIGITAL_OUT not in capabilities:
        diags.append(
            Diagnostic(
                code="ERR_BLOCK_GPIO_NO_OUTPUT",
                severity=DiagnosticSeverity.ERROR,
                message=f"Bloco '{bdef.title}' exige saída digital, mas GPIO{gpio_num} é somente entrada.",
                suggestion="Troque para um GPIO com suporte a saída (ex.: GPIO2, GPIO4, GPIO16–GPIO33).",
                gpio=gpio_num,
                graph_id=graph.id,
                node_id=node.id,
                target_kind="block",
                target_id=node.id,
            )
        )
    elif req_cap == "pwm" and GpioCapability.PWM not in capabilities:
        diags.append(
            Diagnostic(
                code="ERR_BLOCK_GPIO_NO_PWM",
                severity=DiagnosticSeverity.ERROR,
                message=f"Bloco '{bdef.title}' exige PWM, mas GPIO{gpio_num} não suporta saída PWM.",
                gpio=gpio_num,
                graph_id=graph.id,
                node_id=node.id,
                target_kind="block",
                target_id=node.id,
            )
        )
    elif req_cap == "adc":
        has_adc1 = GpioCapability.ADC1 in capabilities
        has_adc2 = GpioCapability.ADC2 in capabilities
        if not (has_adc1 or has_adc2):
            diags.append(
                Diagnostic(
                    code="ERR_BLOCK_GPIO_NO_ADC",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Bloco '{bdef.title}' exige ADC, mas GPIO{gpio_num} não possui canal analógico.",
                    gpio=gpio_num,
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )
        elif has_adc2 and not has_adc1 and project.features.wifi_enabled:
            diags.append(
                Diagnostic(
                    code="ERR_BLOCK_ADC2_WIFI_CONFLICT",
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"Bloco '{bdef.title}' lê ADC2 em GPIO{gpio_num}, incompatível com Wi-Fi ativo."
                    ),
                    suggestion="Use um pino ADC1 (GPIO32–GPIO39).",
                    gpio=gpio_num,
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )
    elif req_cap == "dac" and GpioCapability.DAC not in capabilities:
        diags.append(
            Diagnostic(
                code="ERR_BLOCK_GPIO_NO_DAC",
                severity=DiagnosticSeverity.ERROR,
                message=f"Bloco '{bdef.title}' exige DAC, mas apenas GPIO25 e GPIO26 possuem DAC no ESP32.",
                gpio=gpio_num,
                graph_id=graph.id,
                node_id=node.id,
                target_kind="block",
                target_id=node.id,
            )
        )

    # Check mode consistency between block operation and project GPIO configuration
    cfg = project.get_gpio_config(gpio_num)
    if cfg is not None and cfg.mode != GpioMode.UNASSIGNED:
        if req_cap == "digital_out" and cfg.mode in {GpioMode.DIGITAL_IN, GpioMode.ADC, GpioMode.INTERRUPT}:
            diags.append(
                Diagnostic(
                    code="WARN_BLOCK_GPIO_MODE_CONFLICT",
                    severity=DiagnosticSeverity.WARNING,
                    message=(
                        f"Bloco '{bdef.title}' escreve em GPIO{gpio_num}, mas o pino está configurado "
                        f"como '{cfg.mode.value}' no projeto."
                    ),
                    suggestion="Altere o modo do GPIO para 'digital_out' no Inspector do pino.",
                    gpio=gpio_num,
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )
        elif req_cap == "adc" and cfg.mode in {GpioMode.DIGITAL_OUT, GpioMode.PWM, GpioMode.DAC}:
            diags.append(
                Diagnostic(
                    code="WARN_BLOCK_GPIO_MODE_CONFLICT",
                    severity=DiagnosticSeverity.WARNING,
                    message=(
                        f"Bloco '{bdef.title}' faz leitura ADC em GPIO{gpio_num}, mas o pino está "
                        f"configurado como '{cfg.mode.value}'."
                    ),
                    gpio=gpio_num,
                    graph_id=graph.id,
                    node_id=node.id,
                    target_kind="block",
                    target_id=node.id,
                )
            )

    return diags


def _find_cycle_nodes(adj: dict[str, set[str]]) -> set[str]:
    """Return all nodes that participate in a directed cycle."""
    in_cycle: set[str] = set()
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    stack: list[str] = []

    def dfs(u: str) -> None:
        state[u] = 1
        stack.append(u)
        for v in adj.get(u, ()):
            st = state.get(v, 0)
            if st == 0:
                dfs(v)
            elif st == 1:
                idx = stack.index(v)
                in_cycle.update(stack[idx:])
        stack.pop()
        state[u] = 2

    for node in list(adj.keys()):
        if state.get(node, 0) == 0:
            dfs(node)
    return in_cycle
