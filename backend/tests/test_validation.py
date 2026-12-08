"""Tests for ESP32 GPIO validation rules (input-only, flash, strapping, ADC2/Wi-Fi, DAC, UART0)."""

from __future__ import annotations

from pathlib import Path

from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.loader import PackageManager
from esp_ide.project.models import GpioConfig, GpioMode, InitialState, PullMode
from esp_ide.project.store import create_project_for_board
from esp_ide.validation.engine import validate_project

REPO_ROOT = Path(__file__).resolve().parents[2]


def _setup_esp32_project(tmp_path: Path):
    hw = HardwareRegistry()
    mgr = PackageManager(
        builtin_dir=REPO_ROOT / "packages",
        user_dir=tmp_path / "user_pkgs",
        hardware_registry=hw,
        component_registry=ComponentRegistry(),
    )
    mgr.reload_all()
    board, mcu = hw.get_board_with_mcu("doit.esp32-devkit-v1-30pin")  # type: ignore[misc]
    project = create_project_for_board("Test", board, mcu, "espressif.esp32-devkit-v1")
    return project, board, mcu


def test_input_only_pin_rejects_output_and_internal_pull(tmp_path: Path) -> None:
    project, board, mcu = _setup_esp32_project(tmp_path)
    project.set_gpio_config(
        GpioConfig(gpio=34, mode=GpioMode.DIGITAL_OUT, pull=PullMode.PULL_UP)
    )
    report = validate_project(project, board, mcu)
    codes = {d.code for d in report.diagnostics}
    assert not report.valid
    assert "ERR_GPIO_INPUT_ONLY" in codes
    assert "ERR_GPIO_NO_INTERNAL_PULL_UP" in codes


def test_flash_reserved_gpio_produces_error(tmp_path: Path) -> None:
    project, board, mcu = _setup_esp32_project(tmp_path)
    project.set_gpio_config(GpioConfig(gpio=6, mode=GpioMode.DIGITAL_OUT))
    report = validate_project(project, board, mcu)
    codes = {d.code for d in report.diagnostics}
    assert not report.valid
    assert "ERR_GPIO_FLASH_RESERVED" in codes
    assert "ERR_GPIO_NOT_EXPOSED" in codes


def test_adc2_conflicts_with_wifi_while_adc1_passes(tmp_path: Path) -> None:
    project, board, mcu = _setup_esp32_project(tmp_path)
    project.set_gpio_config(GpioConfig(gpio=4, mode=GpioMode.ADC))  # ADC2_CH0
    project.set_gpio_config(GpioConfig(gpio=32, mode=GpioMode.ADC))  # ADC1_CH4

    # Wi-Fi off -> warning on GPIO4, still valid
    project.features.wifi_enabled = False
    rep_off = validate_project(project, board, mcu)
    assert rep_off.valid
    assert any(d.code == "WARN_GPIO_ADC2_WIFI_CAVEAT" and d.gpio == 4 for d in rep_off.diagnostics)

    # Wi-Fi on -> hard error on GPIO4, zero diagnostics on GPIO32
    project.features.wifi_enabled = True
    rep_on = validate_project(project, board, mcu)
    assert not rep_on.valid
    assert any(d.code == "ERR_GPIO_ADC2_WIFI_CONFLICT" and d.gpio == 4 for d in rep_on.diagnostics)
    assert not any(d.gpio == 32 for d in rep_on.diagnostics)


def test_dac_capability_validation(tmp_path: Path) -> None:
    project, board, mcu = _setup_esp32_project(tmp_path)
    project.set_gpio_config(GpioConfig(gpio=25, mode=GpioMode.DAC))
    project.set_gpio_config(GpioConfig(gpio=23, mode=GpioMode.DAC))
    report = validate_project(project, board, mcu)
    assert any(d.code == "ERR_GPIO_NO_DAC" and d.gpio == 23 for d in report.diagnostics)
    assert not any(d.code == "ERR_GPIO_NO_DAC" and d.gpio == 25 for d in report.diagnostics)


def test_strapping_uart0_and_input_initial_state_warnings(tmp_path: Path) -> None:
    project, board, mcu = _setup_esp32_project(tmp_path)
    project.set_gpio_config(GpioConfig(gpio=12, mode=GpioMode.DIGITAL_OUT))
    project.set_gpio_config(GpioConfig(gpio=1, mode=GpioMode.DIGITAL_OUT))
    project.set_gpio_config(
        GpioConfig(gpio=35, mode=GpioMode.DIGITAL_IN, initial_state=InitialState.HIGH)
    )
    report = validate_project(project, board, mcu)
    codes = {d.code for d in report.diagnostics}
    assert report.valid
    assert "WARN_GPIO_STRAPPING" in codes
    assert "WARN_GPIO_UART0_CONSOLE" in codes
    assert "WARN_INITIAL_STATE_ON_INPUT" in codes
