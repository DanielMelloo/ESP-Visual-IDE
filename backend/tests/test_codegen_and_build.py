"""Phase 3 tests: IR/AST lowering, deterministic C++ codegen, USER_CODE preservation, GCC mapper, and API."""

from __future__ import annotations

import io
import zipfile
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
from esp_ide.build.platformio import parse_gcc_diagnostics
from esp_ide.codegen.cpp_generator import (
    generate_cpp_project,
    materialize_codegen_to_dir,
)
from esp_ide.codegen.ir_builder import build_program_ir
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.loader import PackageManager
from esp_ide.project.models import GraphContainer
from esp_ide.project.store import create_project_for_board

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_starter_blink_codegen_reproducible_and_mapped(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    client = TestClient(app)

    r1 = client.get("/api/codegen/generate")
    r2 = client.get("/api/codegen/generate")
    assert r1.status_code == 200
    assert r1.json()["codegen"] == r2.json()["codegen"]  # Deterministic output

    data = r1.json()
    assert data["valid"] is True
    files_by_path = {f["path"]: f for f in data["codegen"]["files"]}
    assert set(files_by_path.keys()) == {"src/main.cpp", "include/pins.h", "platformio.ini"}

    pio_ini = files_by_path["platformio.ini"]["content"]
    assert "platform = espressif32" in pio_ini
    assert "board = esp32doit-devkit-v1" in pio_ini
    assert "framework = arduino" in pio_ini

    pins_h = files_by_path["include/pins.h"]["content"]
    assert "constexpr uint8_t PIN_LED_ONBOARD = 2;" in pins_h

    main_cpp = files_by_path["src/main.cpp"]["content"]
    assert "int32_t intervalo_ms = 500;" in main_cpp
    assert "Serial.begin(115200);" in main_cpp
    assert "pinMode(PIN_LED_ONBOARD, OUTPUT);" in main_cpp
    assert "digitalWrite(PIN_LED_ONBOARD, HIGH);" in main_cpp
    assert "delay(intervalo_ms);" in main_cpp
    assert "digitalWrite(PIN_LED_ONBOARD, LOW);" in main_cpp

    source_map = files_by_path["src/main.cpp"]["source_block_map"]
    mapped_targets = set(source_map.values())
    assert "setup:setup_pin_cfg" in mapped_targets
    assert "loop:loop_led_on" in mapped_targets
    assert "loop:loop_delay_1" in mapped_targets


def test_control_flow_if_else_repeat_and_isr_codegen(tmp_path: Path) -> None:
    hw = HardwareRegistry()
    mgr = PackageManager(
        builtin_dir=REPO_ROOT / "packages",
        user_dir=tmp_path / "user_pkgs",
        hardware_registry=hw,
        component_registry=ComponentRegistry(),
    )
    mgr.reload_all()
    board, mcu = hw.get_board_with_mcu("doit.esp32-devkit-v1-30pin")  # type: ignore[misc]
    project = create_project_for_board("LogicIR", board, mcu, "espressif.esp32-devkit-v1")
    project.variables = [
        ProjectVariable(id="v_flag", name="flag_irq", data_type=DataType.BOOL, initial_value=False)
    ]
    project.graphs.loop = GraphContainer(
        id="loop",
        name="Loop",
        kind="loop",
        nodes=[
            BlockNode(id="entry", type="entry.loop"),
            BlockNode(id="adc32", type="gpio.analog_read", properties={"gpio": 32}),
            BlockNode(id="cmp", type="logic.compare", properties={"operator": ">", "b_literal": 2000}),
            BlockNode(id="if_n", type="logic.if_else"),
            BlockNode(id="rep", type="logic.repeat", properties={"count": 3}),
            BlockNode(id="pwm18", type="gpio.pwm_write", properties={"gpio": 18, "duty": 200}),
            BlockNode(id="dac25", type="gpio.dac_write", properties={"gpio": 25, "value": 120}),
        ],
        edges=[
            GraphEdge(id="e1", source_node="entry", source_port="exec_out", target_node="if_n", target_port="exec_in", kind=PortKind.EXEC),
            GraphEdge(id="d1", source_node="adc32", source_port="value", target_node="cmp", target_port="a", kind=PortKind.DATA),
            GraphEdge(id="d2", source_node="cmp", source_port="result", target_node="if_n", target_port="condition", kind=PortKind.DATA),
            GraphEdge(id="e2", source_node="if_n", source_port="exec_true", target_node="rep", target_port="exec_in", kind=PortKind.EXEC),
            GraphEdge(id="e3", source_node="rep", source_port="exec_body", target_node="pwm18", target_port="exec_in", kind=PortKind.EXEC),
            GraphEdge(id="e4", source_node="if_n", source_port="exec_false", target_node="dac25", target_port="exec_in", kind=PortKind.EXEC),
        ],
    )
    project.graphs.interrupts = [
        GraphContainer(
            id="isr_btn",
            name="on_button_isr",
            kind="interrupt",
            nodes=[
                BlockNode(id="b_true", type="data.const_bool", properties={"value": True}),
                BlockNode(id="set_flag", type="data.var_set", properties={"variable_id": "v_flag"}),
            ],
            edges=[
                GraphEdge(id="d_isr", source_node="b_true", source_port="value", target_node="set_flag", target_port="value", kind=PortKind.DATA),
            ],
        )
    ]

    ir = build_program_ir(project, board, mcu)
    result = generate_cpp_project(ir)
    main_cpp = next(f.content for f in result.files if f.path == "src/main.cpp")

    assert "IRAM_ATTR void on_button_isr()" in main_cpp
    assert "flag_irq = true;" in main_cpp
    assert "if ((analogRead(32) > 2000.0f))" in main_cpp
    assert "for (int32_t _i_1 = 0; _i_1 < 3; ++_i_1)" in main_cpp
    assert "analogWrite(18, 200);" in main_cpp
    assert "dacWrite(25, 120);" in main_cpp


def test_preserves_manual_user_code_regions_across_regeneration(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    runtime = app.state.runtime
    preview = runtime.generate_firmware()
    target = materialize_codegen_to_dir(preview.codegen, tmp_path / "exported")
    main_file = target / "src" / "main.cpp"

    # Simulate manual edit inside protected region
    text = main_file.read_text(encoding="utf-8")
    edited = text.replace(
        "// <<< USER_CODE_BEGIN:setup_extra >>>\n  // <<< USER_CODE_END:setup_extra >>>",
        "// <<< USER_CODE_BEGIN:setup_extra >>>\n  Serial.println(\"Custom manual hook\");\n  // <<< USER_CODE_END:setup_extra >>>",
    )
    main_file.write_text(edited, encoding="utf-8")

    # Regenerate over existing directory
    materialize_codegen_to_dir(runtime.generate_firmware().codegen, target)
    after = main_file.read_text(encoding="utf-8")
    assert 'Serial.println("Custom manual hook");' in after


def test_gcc_diagnostic_parser_maps_line_to_origin_block() -> None:
    sample_stderr = (
        "src/main.cpp:34:15: error: 'foo' was not declared in this scope\n"
        "include/pins.h:10:1: warning: unused constant\n"
    )
    diags = parse_gcc_diagnostics(sample_stderr, {34: "loop:loop_led_on"})
    assert len(diags) == 2
    assert diags[0].severity == "error"
    assert diags[0].source_block == "loop:loop_led_on"
    assert diags[1].severity == "warning"
    assert diags[1].source_block is None


def test_api_export_zip_and_compile_validation_gate(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    client = TestClient(app)

    # Export ZIP
    zres = client.get("/api/codegen/export-zip")
    assert zres.status_code == 200
    assert zres.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zres.content), "r") as zf:
        names = set(zf.namelist())
        assert {"src/main.cpp", "include/pins.h", "platformio.ini"}.issubset(names)

    # Build status & serial status work even without hardware attached
    assert client.get("/api/build/status").status_code == 200
    assert client.get("/api/serial/status").json()["connected"] is False

    # Introduce hardware error (GPIO34 input-only as output) -> compile must be blocked with exit_code 2
    client.put("/api/project/gpios/34", json={"mode": "digital_out"})
    comp = client.post("/api/build/compile", json={"force": False})
    assert comp.status_code == 200
    body = comp.json()
    assert body["success"] is False
    assert body["exit_code"] == 2
    assert "bloqueada" in body["stderr"].lower()


def test_onboard_led_blocks_respect_board_gpio_and_active_low_polarity(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    client = TestClient(app)

    # 1. ESP32 DevKit V1 (GPIO2 active-high): ON -> HIGH, OFF -> LOW
    r_esp32 = client.put(
        "/api/project/graphs/loop",
        json={
            "nodes": [
                {"id": "l_entry", "type": "entry.loop"},
                {"id": "led_on", "type": "hardware.onboard_led_set", "properties": {"state": "ON"}},
                {"id": "led_off", "type": "hardware.onboard_led_set", "properties": {"state": "OFF"}},
            ],
            "edges": [
                {"id": "e1", "source_node": "l_entry", "source_port": "exec_out", "target_node": "led_on", "target_port": "exec_in", "kind": "exec"},
                {"id": "e2", "source_node": "led_on", "source_port": "exec_out", "target_node": "led_off", "target_port": "exec_in", "kind": "exec"},
            ],
        },
    )
    assert r_esp32.status_code == 200
    assert r_esp32.json()["validation"]["valid"] is True
    assert "loop:led_on" in r_esp32.json()["project"]["gpios"]["2"]["block_ids"]
    cpp_esp32 = next(
        f["content"]
        for f in client.get("/api/codegen/generate").json()["codegen"]["files"]
        if f["path"] == "src/main.cpp"
    )
    assert "digitalWrite(PIN_LED_ONBOARD, HIGH);" in cpp_esp32
    assert "digitalWrite(PIN_LED_ONBOARD, LOW);" in cpp_esp32

    # 2. NodeMCU ESP8266 (GPIO2 active-low): ON -> LOW, auto-emits pinMode(PIN_LED_ONBOARD, OUTPUT)
    client.post(
        "/api/project/new",
        json={"name": "Blink NodeMCU", "board_id": "nodemcu.esp8266-v2-30pin", "framework": "arduino"},
    )
    client.put(
        "/api/project/graphs/loop",
        json={
            "nodes": [
                {"id": "l_entry", "type": "entry.loop"},
                {"id": "led_on", "type": "hardware.onboard_led_set", "properties": {"state": "ON"}},
            ],
            "edges": [
                {"id": "e1", "source_node": "l_entry", "source_port": "exec_out", "target_node": "led_on", "target_port": "exec_in", "kind": "exec"},
            ],
        },
    )
    cpp_8266 = next(
        f["content"]
        for f in client.get("/api/codegen/generate").json()["codegen"]["files"]
        if f["path"] == "src/main.cpp"
    )
    assert "pinMode(PIN_LED_ONBOARD, OUTPUT);" in cpp_8266
    assert "digitalWrite(PIN_LED_ONBOARD, LOW);" in cpp_8266


def test_async_build_job_reports_blocked_status_with_error_summary(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    client = TestClient(app)

    # Introduce validation error -> /api/build/start must immediately return 'blocked' with error details
    client.put("/api/project/gpios/34", json={"mode": "digital_out"})
    res = client.post("/api/build/start", json={"action": "compile", "force": False})
    assert res.status_code == 200
    job = res.json()
    assert job["status"] == "blocked"
    assert job["error_summary"] is not None
    assert any("ERR_GPIO_INPUT_ONLY" in ln for ln in job["lines"])

    polled = client.get("/api/build/job").json()
    assert polled["status"] == "blocked"
    assert polled["job_id"] == job["job_id"]
