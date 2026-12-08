"""Tests for project persistence (.espide.json) and PRD Section 5 project tree."""

from __future__ import annotations

from pathlib import Path

from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.loader import PackageManager
from esp_ide.project.models import GpioConfig, GpioMode, InitialState
from esp_ide.project.store import (
    build_project_tree,
    create_project_for_board,
    load_project_file,
    save_project_file,
)
from esp_ide.validation.engine import validate_project

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_project_save_load_roundtrip_and_tree(tmp_path: Path) -> None:
    hw = HardwareRegistry()
    mgr = PackageManager(
        builtin_dir=REPO_ROOT / "packages",
        user_dir=tmp_path / "user_pkgs",
        hardware_registry=hw,
        component_registry=ComponentRegistry(),
    )
    mgr.reload_all()
    board, mcu = hw.get_board_with_mcu("doit.esp32-devkit-v1-30pin")  # type: ignore[misc]

    project = create_project_for_board(
        name="Automação Estufa",
        board=board,
        mcu=mcu,
        package_id="espressif.esp32-devkit-v1",
    )
    project.set_gpio_config(
        GpioConfig(
            gpio=21,
            alias="I2C_SDA",
            mode=GpioMode.I2C_SDA,
            initial_state=InitialState.HIGH,
            notes="Sensor BME280",
        )
    )

    out_file = save_project_file(project, tmp_path / "estufa.espide.json")
    reloaded = load_project_file(out_file)
    assert reloaded.metadata.name == "Automação Estufa"
    assert reloaded.get_gpio_config(21) is not None
    assert reloaded.get_gpio_config(21).alias == "I2C_SDA"  # type: ignore[union-attr]

    report = validate_project(reloaded, board, mcu)
    tree = build_project_tree(reloaded, board, mcu, report.diagnostics)
    child_kinds = [c.kind for c in tree.children]
    expected_kinds = [
        "board",
        "mcu",
        "gpio_group",
        "component_group",
        "graph_setup",
        "graph_loop",
        "variable_group",
        "event_group",
        "interrupt_group",
        "timer_group",
        "function_group",
        "module_group",
        "schematic",
    ]
    assert child_kinds == expected_kinds
