"""Tests for built-in ESP32 package loading, external package import, and security checks."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from esp_ide.components.registry import ComponentRegistry
from esp_ide.hardware.registry import HardwareRegistry
from esp_ide.packages.loader import PackageLoadError, PackageManager
from esp_ide.packages.models import TrustLevel

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILTIN_PACKAGES = REPO_ROOT / "packages"


def _make_manager(tmp_path: Path) -> PackageManager:
    return PackageManager(
        builtin_dir=BUILTIN_PACKAGES,
        user_dir=tmp_path / "user_packages",
        hardware_registry=HardwareRegistry(),
        component_registry=ComponentRegistry(),
    )


def test_loads_builtin_esp32_devkit_v1_package(tmp_path: Path) -> None:
    mgr = _make_manager(tmp_path)
    pkgs = mgr.reload_all()

    assert mgr.load_errors == []
    assert len(pkgs) >= 2
    by_id = {p.manifest.id: p for p in pkgs}
    assert "espressif.esp32-devkit-v1" in by_id
    assert "esp-visual.basic-components" in by_id
    assert by_id["espressif.esp32-devkit-v1"].trust_level == TrustLevel.BUILTIN
    assert len(mgr.component_registry.list_components()) >= 8

    board = mgr.hardware_registry.get_board("doit.esp32-devkit-v1-30pin")
    mcu = mgr.hardware_registry.get_mcu("espressif.esp32-wroom-32")
    assert board is not None
    assert mcu is not None
    assert board.pin_count == 30
    assert len(board.pins) == 30
    assert len([p for p in board.pins if p.side.value == "left"]) == 15
    assert len([p for p in board.pins if p.side.value == "right"]) == 15
    # Verify GPIO0 is on MCU but not exposed on the 30-pin header
    assert mcu.get_gpio(0) is not None
    assert 0 not in board.exposed_gpios()
    assert 2 in board.exposed_gpios()


def test_import_external_component_package_zip_without_modifying_core(tmp_path: Path) -> None:
    mgr = _make_manager(tmp_path)
    mgr.reload_all()

    pkg_src = tmp_path / "ext_led_pkg"
    (pkg_src / "components").mkdir(parents=True)
    (pkg_src / "package.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "id": "community.basic-led",
                "name": "Community Basic LED",
                "version": "0.1.0",
                "kind": "components",
                "author": "Community",
                "contents": {"components": ["components/led-5mm.json"]},
            }
        ),
        encoding="utf-8",
    )
    (pkg_src / "components" / "led-5mm.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "id": "generic.led-5mm-red",
                "name": "LED 5mm Vermelho",
                "category": "led",
                "terminals": [
                    {"id": "anode", "label": "A (+)", "kind": "digital", "polarity": "anode"},
                    {"id": "cathode", "label": "K (-)", "kind": "gnd", "polarity": "cathode"},
                ],
                "electrical_limits": {
                    "nominal_voltage_v": 2.0,
                    "typical_current_ma": 10.0,
                    "max_current_ma": 20.0,
                    "requires_current_limiting_resistor": True,
                },
                "provenance": {
                    "source": "Generic 5mm Red LED Datasheet",
                    "version": "1.0",
                    "verification_status": "unverified",
                },
            }
        ),
        encoding="utf-8",
    )

    zip_path = tmp_path / "community-basic-led.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for file_path in pkg_src.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.relative_to(pkg_src))

    loaded = mgr.import_package_from_path(zip_path)
    assert loaded.manifest.id == "community.basic-led"
    assert loaded.trust_level == TrustLevel.UNTRUSTED
    assert len(loaded.warnings) >= 1
    assert mgr.component_registry.get_component("generic.led-5mm-red") is not None


def test_rejects_path_traversal_in_manifest(tmp_path: Path) -> None:
    mgr = _make_manager(tmp_path)
    bad_pkg = tmp_path / "bad_pkg"
    bad_pkg.mkdir()
    (bad_pkg / "package.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "id": "bad.traversal",
                "name": "Bad",
                "version": "1.0.0",
                "contents": {"boards": ["../../outside.json"]},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PackageLoadError):
        mgr.load_package_dir(bad_pkg, TrustLevel.UNTRUSTED)
