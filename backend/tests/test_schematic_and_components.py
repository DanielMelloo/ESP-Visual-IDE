"""Phase 4 tests: component catalog, schematic netlist validation, physical wire status, and lib_deps."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from esp_ide.api.app import create_app
from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.loader import PackageManager
from esp_ide.project.models import (
    GpioConfig,
    GpioMode,
    ProjectComponentInstance,
    SchematicModel,
    SchematicNode,
    SchematicNodeKind,
    SchematicWire,
)
from esp_ide.project.store import create_project_for_board
from esp_ide.validation.engine import validate_project

REPO_ROOT = Path(__file__).resolve().parents[2]


def _setup(tmp_path: Path):
    hw = HardwareRegistry()
    comp_reg = ComponentRegistry()
    mgr = PackageManager(
        builtin_dir=REPO_ROOT / "packages",
        user_dir=tmp_path / "user_pkgs",
        hardware_registry=hw,
        component_registry=comp_reg,
    )
    mgr.reload_all()
    board, mcu = hw.get_board_with_mcu("doit.esp32-devkit-v1-30pin")  # type: ignore[misc]
    project = create_project_for_board("ElecTest", board, mcu, "espressif.esp32-devkit-v1")
    return project, board, mcu, comp_reg


def test_starter_schematic_valid_and_physical_verification_toggle(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    client = TestClient(app)

    comps = client.get("/api/components")
    assert comps.status_code == 200
    assert len(comps.json()) >= 8

    ws = client.get("/api/workspace").json()
    assert ws["validation"]["valid"] is True
    assert "comp_led1" in ws["project"]["gpios"]["4"]["component_ids"]
    # Starter wires are planned (not yet physically verified)
    assert any(
        d["code"] == "INFO_SCHEMATIC_UNVERIFIED_WIRES" for d in ws["validation"]["diagnostics"]
    )

    # Mark all wires as physically verified -> INFO_SCHEMATIC_UNVERIFIED_WIRES disappears
    for w in ws["project"]["schematic"]["wires"]:
        res = client.patch(
            f"/api/project/schematic/wires/{w['id']}",
            json={"physical_verified": True},
        )
        assert res.status_code == 200
    after = client.get("/api/workspace").json()
    assert not any(
        d["code"] == "INFO_SCHEMATIC_UNVERIFIED_WIRES" for d in after["validation"]["diagnostics"]
    )


def test_detects_led_missing_resistor_and_reverse_polarity(tmp_path: Path) -> None:
    project, board, mcu, comp_reg = _setup(tmp_path)
    project.components = [
        ProjectComponentInstance(id="led_bad", component_id="generic.led-5mm", name="LED Sem Resistor"),
        ProjectComponentInstance(id="led_rev", component_id="generic.led-5mm", name="LED Invertido"),
    ]
    project.schematic = SchematicModel(
        nodes=[
            SchematicNode(id="b", kind=SchematicNodeKind.BOARD, label="ESP32"),
            SchematicNode(id="n1", kind=SchematicNodeKind.COMPONENT, label="LED1", component_instance_id="led_bad"),
            SchematicNode(id="n2", kind=SchematicNodeKind.COMPONENT, label="LED2", component_instance_id="led_rev"),
            SchematicNode(id="g", kind=SchematicNodeKind.GND_RAIL, label="GND", voltage_v=0.0),
        ],
        wires=[
            # Direct GPIO4 -> LED anode & cathode -> GND (no resistor!)
            SchematicWire(id="w1", from_node="b", from_terminal="gpio:4", to_node="n1", to_terminal="anode"),
            SchematicWire(id="w2", from_node="n1", from_terminal="cathode", to_node="g", to_terminal="gnd"),
            # Reversed polarity: anode -> GND, cathode -> GPIO5
            SchematicWire(id="w3", from_node="n2", from_terminal="anode", to_node="g", to_terminal="gnd"),
            SchematicWire(id="w4", from_node="n2", from_terminal="cathode", to_node="b", to_terminal="gpio:5"),
        ],
    )
    report = validate_project(project, board, mcu, component_registry=comp_reg)
    codes = {d.code for d in report.diagnostics}
    assert not report.valid
    assert "ERR_ELEC_LED_NO_RESISTOR" in codes
    assert "ERR_ELEC_LED_REVERSE_POLARITY" in codes


def test_detects_short_circuit_5v_on_gpio_overvoltage_overcurrent_and_button_pull(tmp_path: Path) -> None:
    project, board, mcu, comp_reg = _setup(tmp_path)
    project.set_gpio_config(GpioConfig(gpio=34, mode=GpioMode.DIGITAL_IN))
    project.components = [
        ProjectComponentInstance(id="oled1", component_id="solomon.oled-ssd1306-i2c", name="OLED"),
        ProjectComponentInstance(id="relay1", component_id="generic.relay-5v-1ch", name="Relé 5V"),
        ProjectComponentInstance(id="btn1", component_id="generic.push-button", name="Botão"),
    ]
    project.schematic = SchematicModel(
        nodes=[
            SchematicNode(id="b", kind=SchematicNodeKind.BOARD, label="ESP32"),
            SchematicNode(id="r5v", kind=SchematicNodeKind.POWER_RAIL, label="5V", voltage_v=5.0),
            SchematicNode(id="r3v3", kind=SchematicNodeKind.POWER_RAIL, label="3V3", voltage_v=3.3),
            SchematicNode(id="g", kind=SchematicNodeKind.GND_RAIL, label="GND", voltage_v=0.0),
            SchematicNode(id="n_oled", kind=SchematicNodeKind.COMPONENT, label="OLED", component_instance_id="oled1"),
            SchematicNode(id="n_relay", kind=SchematicNodeKind.COMPONENT, label="Relé", component_instance_id="relay1"),
            SchematicNode(id="n_btn", kind=SchematicNodeKind.COMPONENT, label="Botão", component_instance_id="btn1"),
        ],
        wires=[
            # Short circuit: 3V3 directly to GND
            SchematicWire(id="w_short", from_node="r3v3", from_terminal="out", to_node="g", to_terminal="gnd"),
            # 5V directly to GPIO16 (over-voltage on 3.3V MCU) & OLED VCC (max 3.6V)
            SchematicWire(id="w_5v_gpio", from_node="r5v", from_terminal="out", to_node="b", to_terminal="gpio:16"),
            SchematicWire(id="w_5v_oled", from_node="r5v", from_terminal="out", to_node="n_oled", to_terminal="vcc"),
            # Relay VCC (70mA) powered directly by GPIO18 (max 40mA)
            SchematicWire(id="w_relay_cur", from_node="b", from_terminal="gpio:18", to_node="n_relay", to_terminal="vcc"),
            # Button on GPIO34 with no pull resistor
            SchematicWire(id="w_btn1", from_node="b", from_terminal="gpio:34", to_node="n_btn", to_terminal="t1"),
            SchematicWire(id="w_btn2", from_node="n_btn", from_terminal="t2", to_node="g", to_terminal="gnd"),
        ],
    )
    report = validate_project(project, board, mcu, component_registry=comp_reg)
    codes = {d.code for d in report.diagnostics}
    assert not report.valid
    assert "ERR_ELEC_SHORT_CIRCUIT" in codes
    assert "ERR_ELEC_OVER_VOLTAGE_GPIO" in codes
    assert "ERR_ELEC_COMPONENT_OVERVOLTAGE" in codes
    assert "ERR_ELEC_GPIO_OVERCURRENT" in codes
    assert "WARN_ELEC_BUTTON_NO_PULL" in codes


def test_component_required_libraries_propagate_to_platformio_ini(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    client = TestClient(app)

    r_add = client.post(
        "/api/project/components",
        json={
            "component_id": "solomon.oled-ssd1306-i2c",
            "name": "OLED Principal",
            "gpio_bindings": {"sda": 21, "scl": 22},
        },
    )
    assert r_add.status_code == 200
    added = next(c for c in r_add.json()["project"]["components"] if c["name"] == "OLED Principal")

    gen = client.get("/api/codegen/generate").json()
    pio_ini = next(f["content"] for f in gen["codegen"]["files"] if f["path"] == "platformio.ini")
    assert "lib_deps =" in pio_ini
    assert "adafruit/Adafruit SSD1306@^2.5.13" in pio_ini

    r_del = client.delete(f"/api/project/components/{added['id']}")
    assert r_del.status_code == 200
    assert not any(c["id"] == added["id"] for c in r_del.json()["project"]["components"])
