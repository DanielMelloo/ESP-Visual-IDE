"""Phase 2 tests: typed block graphs, port/type/cycle validation, GPIO compatibility, and API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from esp_ide.api.app import create_app
from esp_ide.blocks.models import (
    BlockNode,
    DataType,
    GraphEdge,
    PortKind,
    ProjectVariable,
)
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.loader import PackageManager
from esp_ide.project.models import GraphContainer
from esp_ide.project.store import create_project_for_board
from esp_ide.validation.engine import validate_project

REPO_ROOT = Path(__file__).resolve().parents[2]


def _setup_project(tmp_path: Path):
    hw = HardwareRegistry()
    mgr = PackageManager(
        builtin_dir=REPO_ROOT / "packages",
        user_dir=tmp_path / "user_pkgs",
        hardware_registry=hw,
        component_registry=ComponentRegistry(),
    )
    mgr.reload_all()
    board, mcu = hw.get_board_with_mcu("doit.esp32-devkit-v1-30pin")  # type: ignore[misc]
    project = create_project_for_board("GraphTest", board, mcu, "espressif.esp32-devkit-v1")
    return project, board, mcu


def test_starter_blink_graph_is_valid_and_syncs_gpio_block_refs(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
    )
    client = TestClient(app)

    cat = client.get("/api/blocks/catalog")
    assert cat.status_code == 200
    assert len(cat.json()) >= 18

    ws = client.get("/api/workspace").json()
    assert ws["validation"]["valid"] is True
    assert len(ws["project"]["graphs"]["setup"]["nodes"]) == 5
    assert len(ws["project"]["graphs"]["loop"]["nodes"]) == 7
    # Bidirectional traceability: GPIO2 lists the blocks using it in Setup and Loop
    gpio2_refs = ws["project"]["gpios"]["2"]["block_ids"]
    assert "setup:setup_pin_cfg" in gpio2_refs
    assert "loop:loop_led_on" in gpio2_refs
    assert "loop:loop_led_off" in gpio2_refs


def test_rejects_port_kind_and_data_type_mismatches(tmp_path: Path) -> None:
    project, board, mcu = _setup_project(tmp_path)
    project.graphs.loop = GraphContainer(
        id="loop",
        name="Loop",
        kind="loop",
        nodes=[
            BlockNode(id="entry", type="entry.loop"),
            BlockNode(id="str_const", type="data.const_string", properties={"value": "abc"}),
            BlockNode(id="if_blk", type="logic.if_else"),
            BlockNode(id="delay_blk", type="time.delay"),
        ],
        edges=[
            # Valid exec into if_blk
            GraphEdge(
                id="e1",
                source_node="entry",
                source_port="exec_out",
                target_node="if_blk",
                target_port="exec_in",
                kind=PortKind.EXEC,
            ),
            # Type mismatch: string -> bool condition
            GraphEdge(
                id="e2",
                source_node="str_const",
                source_port="value",
                target_node="if_blk",
                target_port="condition",
                kind=PortKind.DATA,
            ),
            # Kind mismatch: exec_true -> data input ms
            GraphEdge(
                id="e3",
                source_node="if_blk",
                source_port="exec_true",
                target_node="delay_blk",
                target_port="ms",
                kind=PortKind.EXEC,
            ),
        ],
    )
    report = validate_project(project, board, mcu)
    codes = {d.code for d in report.diagnostics}
    assert not report.valid
    assert "ERR_EDGE_TYPE_MISMATCH" in codes
    assert "ERR_EDGE_KIND_MISMATCH" in codes


def test_detects_data_cycle_and_incomplete_required_input(tmp_path: Path) -> None:
    project, board, mcu = _setup_project(tmp_path)
    project.graphs.loop = GraphContainer(
        id="loop",
        name="Loop",
        kind="loop",
        nodes=[
            BlockNode(id="entry", type="entry.loop"),
            BlockNode(id="m1", type="data.math", properties={"operator": "+"}),
            BlockNode(id="m2", type="data.math", properties={"operator": "+"}),
            BlockNode(id="if_empty", type="logic.if_else"),
        ],
        edges=[
            GraphEdge(
                id="c1",
                source_node="m1",
                source_port="result",
                target_node="m2",
                target_port="a",
                kind=PortKind.DATA,
            ),
            GraphEdge(
                id="c2",
                source_node="m2",
                source_port="result",
                target_node="m1",
                target_port="a",
                kind=PortKind.DATA,
            ),
            GraphEdge(
                id="e_if",
                source_node="entry",
                source_port="exec_out",
                target_node="if_empty",
                target_port="exec_in",
                kind=PortKind.EXEC,
            ),
        ],
    )
    report = validate_project(project, board, mcu)
    codes = {d.code for d in report.diagnostics}
    assert not report.valid
    assert "ERR_GRAPH_DATA_CYCLE" in codes
    assert "ERR_BLOCK_INCOMPLETE_INPUT" in codes


def test_block_gpio_hardware_compatibility_and_isr_warning(tmp_path: Path) -> None:
    project, board, mcu = _setup_project(tmp_path)
    project.features.wifi_enabled = True
    project.variables = [
        ProjectVariable(id="v_const", name="MAX_PWM", data_type=DataType.INT, initial_value=255, is_const=True)
    ]
    project.graphs.loop = GraphContainer(
        id="loop",
        name="Loop",
        kind="loop",
        nodes=[
            BlockNode(id="entry", type="entry.loop"),
            BlockNode(id="ref34", type="hardware.gpio_ref", properties={"gpio": 34}),
            BlockNode(id="write34", type="gpio.digital_write", properties={"level": "HIGH"}),
            BlockNode(id="dac23", type="gpio.dac_write", properties={"gpio": 23, "value": 100}),
            BlockNode(id="adc4", type="gpio.analog_read", properties={"gpio": 4}),
            BlockNode(id="num1", type="data.const_number", properties={"value": 10}),
            BlockNode(id="set_const", type="data.var_set", properties={"variable_id": "v_const"}),
        ],
        edges=[
            GraphEdge(id="e1", source_node="entry", source_port="exec_out", target_node="write34", target_port="exec_in", kind=PortKind.EXEC),
            GraphEdge(id="g1", source_node="ref34", source_port="gpio", target_node="write34", target_port="gpio", kind=PortKind.GPIO_REF),
            GraphEdge(id="e2", source_node="write34", source_port="exec_out", target_node="dac23", target_port="exec_in", kind=PortKind.EXEC),
            GraphEdge(id="e3", source_node="dac23", source_port="exec_out", target_node="set_const", target_port="exec_in", kind=PortKind.EXEC),
            GraphEdge(id="d1", source_node="num1", source_port="value", target_node="set_const", target_port="value", kind=PortKind.DATA),
        ],
    )
    project.graphs.interrupts = [
        GraphContainer(
            id="interrupt_btn",
            name="ISR Botão",
            kind="interrupt",
            nodes=[BlockNode(id="bad_delay", type="time.delay", properties={"ms": 100})],
        )
    ]

    report = validate_project(project, board, mcu)
    codes = {d.code for d in report.diagnostics}
    assert not report.valid
    assert "ERR_BLOCK_GPIO_NO_OUTPUT" in codes
    assert "ERR_BLOCK_GPIO_NO_DAC" in codes
    assert "ERR_BLOCK_ADC2_WIFI_CONFLICT" in codes
    assert "ERR_VAR_CONST_WRITE" in codes
    assert "WARN_BLOCK_UNSAFE_IN_ISR" in codes


def test_api_variables_and_custom_graph_crud(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
    )
    client = TestClient(app)

    r_var = client.post(
        "/api/project/variables",
        json={"name": "contador", "data_type": "int", "initial_value": 0},
    )
    assert r_var.status_code == 200
    vars_list = r_var.json()["project"]["variables"]
    created = next(v for v in vars_list if v["name"] == "contador")

    r_upd = client.put(
        f"/api/project/variables/{created['id']}",
        json={"initial_value": 42},
    )
    assert r_upd.status_code == 200
    assert next(v for v in r_upd.json()["project"]["variables"] if v["id"] == created["id"])["initial_value"] == 42

    r_graph = client.post(
        "/api/project/graphs",
        json={"name": "Piscar Alerta", "kind": "function"},
    )
    assert r_graph.status_code == 200
    assert len(r_graph.json()["project"]["graphs"]["functions"]) == 1

    r_del = client.delete(f"/api/project/variables/{created['id']}")
    assert r_del.status_code == 200
    assert not any(v["id"] == created["id"] for v in r_del.json()["project"]["variables"])
