"""Project lifecycle: creation from board, portable save/load, and PRD project tree generation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from esp_ide.blocks.models import NodePosition
from esp_ide.hardware.models import BoardDefinition, McuDefinition
from esp_ide.project.models import (
    GpioConfig,
    GpioMode,
    ProjectBoardRef,
    ProjectMetadata,
    ProjectModel,
    ProjectTreeNode,
    SchematicModel,
    SchematicNode,
    SchematicNodeKind,
)
from esp_ide.validation.models import Diagnostic, DiagnosticSeverity


def create_project_for_board(
    name: str,
    board: BoardDefinition,
    mcu: McuDefinition,
    package_id: str,
    framework: str = "arduino",
    description: str = "",
) -> ProjectModel:
    """Create a fresh structured project pre-populated with all GPIOs exposed on the board."""
    gpios: dict[str, GpioConfig] = {}
    exposed = sorted(board.exposed_gpios())
    for gpio_num in exposed:
        gpios[str(gpio_num)] = GpioConfig(gpio=gpio_num, mode=GpioMode.UNASSIGNED)

    return ProjectModel(
        metadata=ProjectMetadata(name=name, description=description),
        board=ProjectBoardRef(
            board_id=board.id,
            mcu_id=mcu.id,
            package_id=package_id,
            framework=framework,
        ),
        gpios=gpios,
        schematic=SchematicModel(
            nodes=[
                SchematicNode(
                    id="sch_board",
                    kind=SchematicNodeKind.BOARD,
                    label=f"{board.manufacturer} {board.model}",
                    position=NodePosition(x=40, y=60),
                )
            ]
        ),
    )


def save_project_file(project: ProjectModel, path: Path) -> Path:
    project.metadata.updated_at = datetime.now(timezone.utc).isoformat()
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(project.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


def load_project_file(path: Path) -> ProjectModel:
    raw = json.loads(path.resolve().read_text(encoding="utf-8"))
    return ProjectModel.model_validate(raw)


def _worst_severity(diagnostics: list[Diagnostic]) -> str | None:
    if any(d.severity == DiagnosticSeverity.ERROR for d in diagnostics):
        return DiagnosticSeverity.ERROR.value
    if any(d.severity == DiagnosticSeverity.WARNING for d in diagnostics):
        return DiagnosticSeverity.WARNING.value
    if any(d.severity == DiagnosticSeverity.INFO for d in diagnostics):
        return DiagnosticSeverity.INFO.value
    return None


def build_project_tree(
    project: ProjectModel,
    board: BoardDefinition | None,
    mcu: McuDefinition | None,
    diagnostics: list[Diagnostic],
) -> ProjectTreeNode:
    """Build the exact PRD Section 5 project tree with live GPIO status and diagnostics."""
    diag_by_gpio: dict[int, list[Diagnostic]] = {}
    diag_by_graph: dict[str, list[Diagnostic]] = {}
    diag_by_component: dict[str, list[Diagnostic]] = {}
    schematic_diags: list[Diagnostic] = []
    for diag in diagnostics:
        if diag.gpio is not None:
            diag_by_gpio.setdefault(diag.gpio, []).append(diag)
        if diag.graph_id is not None:
            diag_by_graph.setdefault(diag.graph_id, []).append(diag)
        if diag.target_kind == "component" and diag.target_id:
            diag_by_component.setdefault(diag.target_id, []).append(diag)
        if diag.target_kind in {"schematic", "component"}:
            schematic_diags.append(diag)

    gpio_children: list[ProjectTreeNode] = []
    gpio_numbers = sorted(
        {int(k) for k in project.gpios.keys()}
        | (board.exposed_gpios() if board is not None else set())
    )
    configured_count = 0

    for gpio_num in gpio_numbers:
        cfg = project.get_gpio_config(gpio_num) or GpioConfig(gpio=gpio_num)
        phys = board.get_physical_pin_for_gpio(gpio_num) if board is not None else None
        if cfg.mode != GpioMode.UNASSIGNED:
            configured_count += 1

        label = f"GPIO{gpio_num}"
        if cfg.alias:
            label = f"GPIO{gpio_num} ({cfg.alias})"

        subtitle_parts: list[str] = []
        if phys is not None:
            subtitle_parts.append(f"P{phys.physical_pin} · {phys.label}")
        subtitle_parts.append(cfg.mode.value)

        gpio_diags = diag_by_gpio.get(gpio_num, [])
        gpio_children.append(
            ProjectTreeNode(
                id=f"gpio:{gpio_num}",
                label=label,
                kind="gpio",
                subtitle=" | ".join(subtitle_parts),
                badge=cfg.mode.value if cfg.mode != GpioMode.UNASSIGNED else None,
                severity=_worst_severity(gpio_diags),
                target_id=str(gpio_num),
            )
        )

    component_children = [
        ProjectTreeNode(
            id=f"component:{comp.id}",
            label=comp.name,
            kind="component",
            subtitle=(
                ", ".join(f"{k}→GPIO{v}" for k, v in comp.gpio_bindings.items())
                if comp.gpio_bindings
                else comp.component_id
            ),
            severity=_worst_severity(diag_by_component.get(comp.id, [])),
            target_id=comp.id,
        )
        for comp in project.components
    ]

    module_children = [
        ProjectTreeNode(id=f"module:{mod}", label=mod, kind="module", target_id=mod)
        for mod in project.modules
    ]

    return ProjectTreeNode(
        id="project:root",
        label=project.metadata.name,
        kind="project",
        subtitle=f"v{project.schema_version} · {project.board.framework}",
        severity=_worst_severity(diagnostics),
        target_id="project",
        children=[
            ProjectTreeNode(
                id="hardware:board",
                label="Placa",
                kind="board",
                subtitle=f"{board.manufacturer} {board.model}" if board else project.board.board_id,
                target_id=project.board.board_id,
            ),
            ProjectTreeNode(
                id="hardware:mcu",
                label="Microcontrolador",
                kind="mcu",
                subtitle=f"{mcu.family} · {mcu.model}" if mcu else project.board.mcu_id,
                target_id=project.board.mcu_id,
            ),
            ProjectTreeNode(
                id="section:gpios",
                label="GPIOs e configurações",
                kind="gpio_group",
                badge=f"{configured_count}/{len(gpio_children)}",
                severity=_worst_severity([d for d in diagnostics if d.gpio is not None]),
                children=gpio_children,
            ),
            ProjectTreeNode(
                id="section:components",
                label="Componentes associados",
                kind="component_group",
                badge=str(len(component_children)),
                severity=_worst_severity(
                    [d for d in diagnostics if d.target_kind == "component"]
                ),
                children=component_children,
            ),
            ProjectTreeNode(
                id="graph:setup",
                label="Setup",
                kind="graph_setup",
                subtitle="Inicialização (void setup)",
                badge=str(len(project.graphs.setup.nodes)),
                severity=_worst_severity(diag_by_graph.get("setup", [])),
                target_id="setup",
            ),
            ProjectTreeNode(
                id="graph:loop",
                label="Loop",
                kind="graph_loop",
                subtitle="Ciclo principal (void loop)",
                badge=str(len(project.graphs.loop.nodes)),
                severity=_worst_severity(diag_by_graph.get("loop", [])),
                target_id="loop",
            ),
            ProjectTreeNode(
                id="section:variables",
                label="Variáveis",
                kind="variable_group",
                badge=str(len(project.variables)),
                children=[
                    ProjectTreeNode(
                        id=f"variable:{v.id}",
                        label=v.name,
                        kind="variable",
                        subtitle=f"{'const ' if v.is_const else ''}{v.data_type.value} = {v.initial_value}",
                        target_id=v.id,
                    )
                    for v in project.variables
                ],
            ),
            ProjectTreeNode(
                id="section:events",
                label="Eventos",
                kind="event_group",
                badge=str(len(project.graphs.events)),
                children=[
                    ProjectTreeNode(id=f"event:{g.id}", label=g.name, kind="graph_event", target_id=g.id)
                    for g in project.graphs.events
                ],
            ),
            ProjectTreeNode(
                id="section:interrupts",
                label="Interrupções",
                kind="interrupt_group",
                badge=str(len(project.graphs.interrupts)),
                children=[
                    ProjectTreeNode(
                        id=f"interrupt:{g.id}", label=g.name, kind="graph_interrupt", target_id=g.id
                    )
                    for g in project.graphs.interrupts
                ],
            ),
            ProjectTreeNode(
                id="section:timers",
                label="Timers",
                kind="timer_group",
                badge=str(len(project.graphs.timers)),
                children=[
                    ProjectTreeNode(id=f"timer:{g.id}", label=g.name, kind="graph_timer", target_id=g.id)
                    for g in project.graphs.timers
                ],
            ),
            ProjectTreeNode(
                id="section:functions",
                label="Funções",
                kind="function_group",
                badge=str(len(project.graphs.functions)),
                children=[
                    ProjectTreeNode(
                        id=f"function:{g.id}", label=g.name, kind="graph_function", target_id=g.id
                    )
                    for g in project.graphs.functions
                ],
            ),
            ProjectTreeNode(
                id="section:modules",
                label="Módulos",
                kind="module_group",
                badge=str(len(module_children)),
                children=module_children,
            ),
            ProjectTreeNode(
                id="section:schematic",
                label="Esquema elétrico",
                kind="schematic",
                subtitle=f"{len(project.schematic.nodes)} nó(s) · {len(project.schematic.wires)} fio(s)",
                badge=str(len(project.schematic.wires)),
                severity=_worst_severity(schematic_diags),
                target_id="schematic",
            ),
        ],
    )
