"""Netlist-based electrical validation and GPIO-to-component traceability (PRD Sections 9 & 11)."""

from __future__ import annotations

from collections import defaultdict

from esp_ide.components.models import ComponentDefinition
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.models import BoardDefinition, GpioRestriction, McuDefinition
from esp_ide.project.models import (
    GpioMode,
    ProjectComponentInstance,
    ProjectModel,
    PullMode,
    SchematicNode,
    SchematicNodeKind,
)
from esp_ide.validation.models import Diagnostic, DiagnosticSeverity

Endpoint = tuple[str, str]  # (schematic_node_id, terminal_id)


class _DisjointSet:
    def __init__(self) -> None:
        self.parent: dict[Endpoint, Endpoint] = {}

    def find(self, x: Endpoint) -> Endpoint:
        if x not in self.parent:
            self.parent[x] = x
            return x
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: Endpoint, b: Endpoint) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _parse_board_terminal(terminal_id: str) -> tuple[str, int | float | None]:
    """Parse board terminal ids like 'gpio:4', 'power:3v3', 'power:5v', 'gnd', 'en'."""
    t = terminal_id.lower().strip()
    if t.startswith("gpio:"):
        try:
            return ("gpio", int(t.split(":", 1)[1]))
        except ValueError:
            return ("unknown", None)
    if t in {"power:3v3", "3v3"}:
        return ("power", 3.3)
    if t in {"power:5v", "power:vin", "vin", "5v"}:
        return ("power", 5.0)
    if t.startswith("gnd"):
        return ("gnd", 0.0)
    if t == "en":
        return ("en", None)
    return ("unknown", None)


def sync_gpio_component_references(
    project: ProjectModel,
    component_registry: ComponentRegistry | None,
) -> None:
    """Keep GpioConfig.component_ids and schematic_ref synchronized with project components & wires."""
    comp_ids_by_gpio: dict[int, list[str]] = defaultdict(list)
    schematic_ref_by_gpio: dict[int, str] = {}

    for inst in project.components:
        for gpio_num in inst.gpio_bindings.values():
            if inst.id not in comp_ids_by_gpio[gpio_num]:
                comp_ids_by_gpio[gpio_num].append(inst.id)

    nodes_by_id = {n.id: n for n in project.schematic.nodes}
    for wire in project.schematic.wires:
        for (n_id, term) in ((wire.from_node, wire.from_terminal), (wire.to_node, wire.to_terminal)):
            node = nodes_by_id.get(n_id)
            if node and node.kind == SchematicNodeKind.BOARD:
                kind, val = _parse_board_terminal(term)
                if kind == "gpio" and isinstance(val, int):
                    schematic_ref_by_gpio.setdefault(val, wire.net_label or wire.id)

    for key, cfg in project.gpios.items():
        gnum = int(key)
        cfg.component_ids = comp_ids_by_gpio.get(gnum, [])
        cfg.schematic_ref = schematic_ref_by_gpio.get(gnum)


def validate_schematic_and_components(
    project: ProjectModel,
    board: BoardDefinition | None,
    mcu: McuDefinition | None,
    component_registry: ComponentRegistry | None,
) -> list[Diagnostic]:
    """Validate electrical safety rules on the schematic netlist and component bindings."""
    diags: list[Diagnostic] = []
    sync_gpio_component_references(project, component_registry)

    if component_registry is None:
        return diags

    # Verify all referenced component definitions exist
    inst_by_id: dict[str, ProjectComponentInstance] = {}
    def_by_inst_id: dict[str, ComponentDefinition] = {}
    for inst in project.components:
        inst_by_id[inst.id] = inst
        cdef = component_registry.get_component(inst.component_id)
        if cdef is None:
            diags.append(
                Diagnostic(
                    code="ERR_COMPONENT_UNKNOWN",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Definição de componente '{inst.component_id}' não encontrada nos pacotes carregados.",
                    target_kind="component",
                    target_id=inst.id,
                )
            )
        else:
            def_by_inst_id[inst.id] = cdef

    schematic = project.schematic
    if not schematic.nodes and not schematic.wires:
        return diags

    nodes_by_id: dict[str, SchematicNode] = {n.id: n for n in schematic.nodes}
    dsu = _DisjointSet()
    connected_endpoints: set[Endpoint] = set()

    for wire in schematic.wires:
        if wire.from_node not in nodes_by_id or wire.to_node not in nodes_by_id:
            diags.append(
                Diagnostic(
                    code="ERR_SCHEMATIC_DANGLING_WIRE",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Fio '{wire.id}' referencia um nó inexistente no esquema elétrico.",
                    target_kind="schematic",
                    target_id=wire.id,
                )
            )
            continue
        ep_a = (wire.from_node, wire.from_terminal)
        ep_b = (wire.to_node, wire.to_terminal)
        dsu.union(ep_a, ep_b)
        connected_endpoints.add(ep_a)
        connected_endpoints.add(ep_b)

    # Group connected endpoints into nets
    nets: dict[Endpoint, list[Endpoint]] = defaultdict(list)
    for ep in connected_endpoints:
        nets[dsu.find(ep)].append(ep)

    # Analyze electrical properties of each net
    net_has_gnd: dict[Endpoint, bool] = {}
    net_voltages: dict[Endpoint, set[float]] = {}
    net_gpios: dict[Endpoint, set[int]] = {}
    net_resistors: dict[Endpoint, list[str]] = defaultdict(list)  # schematic_node_id of resistors on this net

    for net_root, endpoints in nets.items():
        has_gnd = False
        voltages: set[float] = set()
        gpios: set[int] = set()

        for node_id, term_id in endpoints:
            snode = nodes_by_id.get(node_id)
            if snode is None:
                continue
            if snode.kind == SchematicNodeKind.GND_RAIL:
                has_gnd = True
            elif snode.kind == SchematicNodeKind.POWER_RAIL:
                voltages.add(round(float(snode.voltage_v or 3.3), 2))
            elif snode.kind == SchematicNodeKind.BOARD:
                tkind, tval = _parse_board_terminal(term_id)
                if tkind == "gnd":
                    has_gnd = True
                elif tkind == "power" and isinstance(tval, (int, float)):
                    voltages.add(round(float(tval), 2))
                elif tkind == "gpio" and isinstance(tval, int):
                    gpios.add(tval)
            elif snode.kind == SchematicNodeKind.COMPONENT and snode.component_instance_id:
                cdef = def_by_inst_id.get(snode.component_instance_id)
                if cdef and cdef.category == "resistor":
                    net_resistors[net_root].append(snode.id)

        net_has_gnd[net_root] = has_gnd
        net_voltages[net_root] = voltages
        net_gpios[net_root] = gpios

        # 1. Short-circuit checks on the net
        if has_gnd and voltages:
            v_list = ", ".join(f"{v}V" for v in sorted(voltages))
            diags.append(
                Diagnostic(
                    code="ERR_ELEC_SHORT_CIRCUIT",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Curto-circuito detectado no esquema: alimentação ({v_list}) conectada diretamente ao GND.",
                    suggestion="Remova o fio direto entre alimentação e GND ou insira a carga/resistor apropriado.",
                    target_kind="schematic",
                    target_id=net_root[0],
                )
            )
        if len(voltages) > 1:
            v_list = ", ".join(f"{v}V" for v in sorted(voltages))
            diags.append(
                Diagnostic(
                    code="ERR_ELEC_POWER_RAIL_SHORT",
                    severity=DiagnosticSeverity.ERROR,
                    message=f"Conflito de barramentos: tensões diferentes ({v_list}) estão ligadas no mesmo nó.",
                    suggestion="Separe os barramentos de 3.3V e 5V (VIN).",
                    target_kind="schematic",
                    target_id=net_root[0],
                )
            )

        # 2. Over-voltage directly on MCU GPIO
        if gpios and voltages and mcu is not None:
            max_v = mcu.electrical_limits.max_input_voltage_v
            for v in sorted(voltages):
                if v > max_v:
                    for g in sorted(gpios):
                        diags.append(
                            Diagnostic(
                                code="ERR_ELEC_OVER_VOLTAGE_GPIO",
                                severity=DiagnosticSeverity.ERROR,
                                message=(
                                    f"Sobretensão perigosa em GPIO{g}: conectado a {v}V, mas o {mcu.model} "
                                    f"tolera no máximo {max_v}V (não tolerante a 5V)."
                                ),
                                suggestion="Use alimentação 3V3 ou um conversor de nível lógico (level shifter) / divisor resistivo.",
                                gpio=g,
                                target_kind="gpio",
                                target_id=str(g),
                            )
                        )

        # 3. Output GPIO directly shorted to GND or VCC
        if gpios and (has_gnd or voltages):
            for g in sorted(gpios):
                cfg = project.get_gpio_config(g)
                if cfg and cfg.mode in {GpioMode.DIGITAL_OUT, GpioMode.PWM, GpioMode.DAC}:
                    rail = "GND" if has_gnd else f"{sorted(voltages)[0]}V"
                    diags.append(
                        Diagnostic(
                            code="ERR_ELEC_GPIO_SHORT_TO_RAIL",
                            severity=DiagnosticSeverity.ERROR,
                            message=(
                                f"GPIO{g} está configurado como saída ('{cfg.mode.value}') e ligado diretamente a {rail} sem carga."
                            ),
                            suggestion="Evite curto-circuitar pinos de saída diretamente em GND ou VCC.",
                            gpio=g,
                            target_kind="gpio",
                            target_id=str(g),
                        )
                    )

    # Helper to find the other net across a resistor node
    def _resistor_other_net(res_node_id: str, current_net: Endpoint) -> Endpoint | None:
        for term in ("t1", "t2"):
            ep = (res_node_id, term)
            if ep in connected_endpoints:
                r = dsu.find(ep)
                if r != current_net:
                    return r
        return None

    # 4. Per-component electrical checks
    for snode in schematic.nodes:
        if snode.kind != SchematicNodeKind.COMPONENT or not snode.component_instance_id:
            continue
        inst = inst_by_id.get(snode.component_instance_id)
        cdef = def_by_inst_id.get(snode.component_instance_id)
        if inst is None or cdef is None:
            continue

        term_nets: dict[str, Endpoint] = {}
        for term in cdef.terminals:
            ep = (snode.id, term.id)
            if ep in connected_endpoints:
                term_nets[term.id] = dsu.find(ep)
            elif term.required:
                diags.append(
                    Diagnostic(
                        code="WARN_ELEC_UNCONNECTED_TERMINAL",
                        severity=DiagnosticSeverity.WARNING,
                        message=f"Terminal obrigatório '{term.label}' de '{inst.name}' não está conectado no esquema.",
                        target_kind="component",
                        target_id=inst.id,
                    )
                )

        limits = cdef.electrical_limits

        # 4a. LED checks: reverse polarity & missing current-limiting resistor
        if limits.requires_current_limiting_resistor and "anode" in term_nets and "cathode" in term_nets:
            an_net = term_nets["anode"]
            ka_net = term_nets["cathode"]

            an_is_gnd = net_has_gnd.get(an_net, False)
            an_is_drive = bool(net_voltages.get(an_net)) or bool(net_gpios.get(an_net))
            ka_is_gnd = net_has_gnd.get(ka_net, False)
            ka_is_drive = bool(net_voltages.get(ka_net)) or bool(net_gpios.get(ka_net))

            if an_is_gnd and ka_is_drive:
                diags.append(
                    Diagnostic(
                        code="ERR_ELEC_LED_REVERSE_POLARITY",
                        severity=DiagnosticSeverity.ERROR,
                        message=f"Polaridade invertida em '{inst.name}': Ânodo (+) ligado ao GND e Cátodo (-) em alimentação/GPIO.",
                        suggestion="Inverta as ligações: Ânodo (+) para o GPIO/3V3 (via resistor) e Cátodo (-) para GND.",
                        target_kind="component",
                        target_id=inst.id,
                    )
                )

            # Direct connection between drive & GND without any series resistor on either terminal
            if an_is_drive and ka_is_gnd:
                has_series_resistor = bool(net_resistors.get(an_net)) or bool(net_resistors.get(ka_net))
                if not has_series_resistor:
                    diags.append(
                        Diagnostic(
                            code="ERR_ELEC_LED_NO_RESISTOR",
                            severity=DiagnosticSeverity.ERROR,
                            message=(
                                f"'{inst.name}' está conectado diretamente entre GPIO/alimentação e GND sem resistor limitador de corrente."
                            ),
                            suggestion="Insira um resistor de 220 Ω (ou 330 Ω) em série com o LED para proteger o LED e o GPIO do ESP32.",
                            target_kind="component",
                            target_id=inst.id,
                        )
                    )

        # 4b. Power supply voltage & GPIO overcurrent checks for VCC terminals
        for term in cdef.terminals:
            if term.kind != "power" or term.id not in term_nets:
                continue
            p_net = term_nets[term.id]
            voltages = net_voltages.get(p_net, set())
            gpios = net_gpios.get(p_net, set())

            for v in sorted(voltages):
                if limits.max_voltage_v is not None and v > limits.max_voltage_v:
                    diags.append(
                        Diagnostic(
                            code="ERR_ELEC_COMPONENT_OVERVOLTAGE",
                            severity=DiagnosticSeverity.ERROR,
                            message=(
                                f"Sobretensão em '{inst.name}': alimentado com {v}V, acima do limite "
                                f"máximo de {limits.max_voltage_v}V."
                            ),
                            suggestion=f"Conecte VCC de '{inst.name}' a uma fonte compatível ({limits.nominal_voltage_v or limits.max_voltage_v}V).",
                            target_kind="component",
                            target_id=inst.id,
                        )
                    )
                if limits.min_voltage_v is not None and v < limits.min_voltage_v:
                    diags.append(
                        Diagnostic(
                            code="WARN_ELEC_COMPONENT_UNDERVOLTAGE",
                            severity=DiagnosticSeverity.WARNING,
                            message=(
                                f"Subtensão em '{inst.name}': alimentado com {v}V, abaixo do mínimo "
                                f"recomendado de {limits.min_voltage_v}V."
                            ),
                            suggestion=f"Alimente '{inst.name}' com {limits.nominal_voltage_v or limits.min_voltage_v}V (ex.: pino VIN 5V).",
                            target_kind="component",
                            target_id=inst.id,
                        )
                    )

            # Driving a component VCC directly from a GPIO pin
            if gpios and mcu is not None and limits.typical_current_ma is not None:
                cur = limits.typical_current_ma
                abs_max = mcu.electrical_limits.absolute_max_gpio_current_ma
                rec_max = mcu.electrical_limits.recommended_gpio_current_ma
                for g in sorted(gpios):
                    if cur > abs_max:
                        diags.append(
                            Diagnostic(
                                code="ERR_ELEC_GPIO_OVERCURRENT",
                                severity=DiagnosticSeverity.ERROR,
                                message=(
                                    f"Sobrecorrente crítica: '{inst.name}' (~{cur} mA) está sendo alimentado "
                                    f"pelo GPIO{g} (máximo absoluto {abs_max} mA)."
                                ),
                                suggestion="Alimente o componente pelo barramento 3V3 ou VIN (5V) e use o GPIO apenas para o sinal lógico.",
                                gpio=g,
                                target_kind="component",
                                target_id=inst.id,
                            )
                        )
                    elif cur > rec_max:
                        diags.append(
                            Diagnostic(
                                code="WARN_ELEC_GPIO_HIGH_CURRENT",
                                severity=DiagnosticSeverity.WARNING,
                                message=(
                                    f"Corrente elevada no GPIO{g}: '{inst.name}' consome ~{cur} mA "
                                    f"(recomendado até {rec_max} mA por pino)."
                                ),
                                suggestion="Alimente pelo barramento de potência (3V3/VIN) ou use transistor/driver.",
                                gpio=g,
                                target_kind="component",
                                target_id=inst.id,
                            )
                        )

        # 4c. Push button pull-up / pull-down verification
        if cdef.category == "button" and limits.requires_pull_resistor:
            button_gpios: set[int] = set()
            has_ext_pull = False
            for net_root in term_nets.values():
                button_gpios.update(net_gpios.get(net_root, set()))
                for res_id in net_resistors.get(net_root, []):
                    other = _resistor_other_net(res_id, net_root)
                    if other and (net_has_gnd.get(other, False) or bool(net_voltages.get(other))):
                        has_ext_pull = True
            for g in sorted(button_gpios):
                cfg = project.get_gpio_config(g)
                has_internal_pull = cfg is not None and cfg.pull != PullMode.NONE
                if not has_internal_pull and not has_ext_pull:
                    spec = mcu.get_gpio(g) if mcu else None
                    no_int_pull = (
                        spec is not None and GpioRestriction.NO_INTERNAL_PULL in spec.restrictions
                    )
                    suggestion = (
                        f"GPIO{g} não possui pull interno: adicione um resistor externo de 10 kΩ para 3V3 no esquema."
                        if no_int_pull
                        else f"Configure 'Pull-Up interno' em GPIO{g} no Inspector ou adicione um resistor externo de 10 kΩ."
                    )
                    diags.append(
                        Diagnostic(
                            code="WARN_ELEC_BUTTON_NO_PULL",
                            severity=DiagnosticSeverity.WARNING,
                            message=f"Botão '{inst.name}' em GPIO{g} sem resistor de pull-up/pull-down (entrada flutuante).",
                            suggestion=suggestion,
                            gpio=g,
                            target_kind="component",
                            target_id=inst.id,
                        )
                    )

        # 4d. Check component GPIO binding consistency with schematic signal wires
        detected_gpios: set[int] = set()
        for term in cdef.terminals:
            if term.kind in {"digital", "analog", "i2c_sda", "i2c_scl", "pwm"} and term.id in term_nets:
                t_net = term_nets[term.id]
                detected_gpios.update(net_gpios.get(t_net, set()))
                for res_id in net_resistors.get(t_net, []):
                    other = _resistor_other_net(res_id, t_net)
                    if other:
                        detected_gpios.update(net_gpios.get(other, set()))

        if detected_gpios and inst.gpio_bindings:
            bound_gpios = set(inst.gpio_bindings.values())
            if not (bound_gpios & detected_gpios):
                diags.append(
                    Diagnostic(
                        code="WARN_ELEC_BINDING_MISMATCH",
                        severity=DiagnosticSeverity.WARNING,
                        message=(
                            f"Divergência em '{inst.name}': associado a GPIO{sorted(bound_gpios)}, "
                            f"mas ligado no esquema a GPIO{sorted(detected_gpios)}."
                        ),
                        suggestion="Alinhe a ligação do esquema elétrico com o pino associado no Inspector do componente.",
                        target_kind="component",
                        target_id=inst.id,
                    )
                )

    # 5. Distinguish drawn/planned schematic wires from physically verified hardware connections (PRD Section 9)
    unverified_wires = [w for w in schematic.wires if not w.physical_verified]
    if unverified_wires:
        diags.append(
            Diagnostic(
                code="INFO_SCHEMATIC_UNVERIFIED_WIRES",
                severity=DiagnosticSeverity.INFO,
                message=(
                    f"{len(unverified_wires)} de {len(schematic.wires)} ligação(ões) do esquema estão "
                    f"marcadas apenas como planejadas (não confirmadas fisicamente na bancada)."
                ),
                suggestion="Clique em cada fio no Esquema Elétrico para confirmar a montagem física antes de energizar a placa.",
                target_kind="schematic",
                target_id="schematic",
            )
        )

    return diags
