"""Phase 5 tests: Library Adapters -> C++ codegen, ESP32-S3 & ESP8266 boards, KiCad .kicad_sym import, package export."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from esp_ide.api.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]

SAMPLE_KICAD_SYM = """(kicad_symbol_lib (version 20231120) (generator "kicad_symbol_editor")
  (symbol "BME280_I2C" (in_bom yes) (on_board yes)
    (property "Reference" "U" (at 0 5 0))
    (property "Value" "BME280 Sensor" (at 0 -5 0))
    (property "Datasheet" "https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf" (at 0 0 0))
    (property "Description" "Digital humidity, pressure and temperature sensor I2C" (at 0 0 0))
    (symbol "BME280_I2C_1_1"
      (pin power_in line (at -10 4 0) (length 2.54) (name "VCC" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
      (pin power_in line (at -10 0 0) (length 2.54) (name "GND" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
      (pin bidirectional line (at 10 4 180) (length 2.54) (name "SDA" (effects (font (size 1.27 1.27)))) (number "3" (effects (font (size 1.27 1.27)))))
      (pin input line (at 10 0 180) (length 2.54) (name "SCL" (effects (font (size 1.27 1.27)))) (number "4" (effects (font (size 1.27 1.27)))))
    )
  )
)
"""


def _client(tmp_path: Path) -> TestClient:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    return TestClient(app)


def test_multiboard_esp32_s3_and_esp8266_support_and_validation(tmp_path: Path) -> None:
    client = _client(tmp_path)

    boards = client.get("/api/hardware/boards").json()
    board_ids = {b["id"] for b in boards}
    assert {
        "doit.esp32-devkit-v1-30pin",
        "espressif.esp32-s3-devkitc-1",
        "nodemcu.esp8266-v2-30pin",
    }.issubset(board_ids)

    # Switch to ESP32-S3: has no DAC -> configuring GPIO4 as DAC must fail
    ws_s3 = client.post(
        "/api/project/new",
        json={
            "name": "Projeto S3",
            "board_id": "espressif.esp32-s3-devkitc-1",
            "framework": "arduino",
        },
    ).json()
    assert ws_s3["mcu"]["family"] == "ESP32-S3"
    s3_dac = client.put("/api/project/gpios/4", json={"mode": "dac"}).json()
    assert not s3_dac["validation"]["valid"]
    assert any(d["code"] == "ERR_GPIO_NO_DAC" for d in s3_dac["validation"]["diagnostics"])
    pio_s3 = next(
        f["content"]
        for f in client.get("/api/codegen/generate").json()["codegen"]["files"]
        if f["path"] == "platformio.ini"
    )
    assert "board = esp32-s3-devkitc-1" in pio_s3

    # Switch to NodeMCU ESP8266: GPIO16 has no internal pull-up; platform must be espressif8266
    ws_8266 = client.post(
        "/api/project/new",
        json={
            "name": "Projeto NodeMCU",
            "board_id": "nodemcu.esp8266-v2-30pin",
            "framework": "arduino",
        },
    ).json()
    assert ws_8266["mcu"]["family"] == "ESP8266"
    r_pull = client.put("/api/project/gpios/16", json={"mode": "digital_in", "pull": "pull_up"}).json()
    assert not r_pull["validation"]["valid"]
    assert any(d["code"] == "ERR_GPIO_NO_INTERNAL_PULL_UP" for d in r_pull["validation"]["diagnostics"])
    pio_8266 = next(
        f["content"]
        for f in client.get("/api/codegen/generate").json()["codegen"]["files"]
        if f["path"] == "platformio.ini"
    )
    assert "platform = espressif8266" in pio_8266
    assert "board = nodemcuv2" in pio_8266


def test_library_adapters_expose_module_blocks_and_emit_cpp(tmp_path: Path) -> None:
    client = _client(tmp_path)

    adapters = client.get("/api/adapters").json()
    adapter_ids = {a["id"] for a in adapters}
    assert {"adafruit.dht-adapter", "espressif.wifi-adapter"}.issubset(adapter_ids)

    catalog_types = {b["type"] for b in client.get("/api/blocks/catalog").json()}
    assert {"module.dht.begin", "module.dht.read_temp", "module.wifi.connect"}.issubset(catalog_types)

    # Put DHT begin + Wi-Fi connect in Setup and Serial.println(DHT temp) in Loop
    r_setup = client.put(
        "/api/project/graphs/setup",
        json={
            "nodes": [
                {"id": "s_entry", "type": "entry.setup"},
                {"id": "s_dht", "type": "module.dht.begin", "properties": {"gpio": 4, "sensor_type": "DHT22"}},
                {"id": "s_wifi", "type": "module.wifi.connect", "properties": {"ssid": "LabIoT", "password": "secret"}},
            ],
            "edges": [
                {"id": "e1", "source_node": "s_entry", "source_port": "exec_out", "target_node": "s_dht", "target_port": "exec_in", "kind": "exec"},
                {"id": "e2", "source_node": "s_dht", "source_port": "exec_out", "target_node": "s_wifi", "target_port": "exec_in", "kind": "exec"},
            ],
        },
    )
    assert r_setup.status_code == 200
    assert r_setup.json()["validation"]["valid"] is True

    r_loop = client.put(
        "/api/project/graphs/loop",
        json={
            "nodes": [
                {"id": "l_entry", "type": "entry.loop"},
                {"id": "l_temp", "type": "module.dht.read_temp", "properties": {"gpio": 4, "sensor_type": "DHT22"}},
                {"id": "l_print", "type": "comm.serial_print", "properties": {"newline": True}},
            ],
            "edges": [
                {"id": "le1", "source_node": "l_entry", "source_port": "exec_out", "target_node": "l_print", "target_port": "exec_in", "kind": "exec"},
                {"id": "ld1", "source_node": "l_temp", "source_port": "temp", "target_node": "l_print", "target_port": "message", "kind": "data"},
            ],
        },
    )
    assert r_loop.status_code == 200
    assert r_loop.json()["validation"]["valid"] is True

    gen = client.get("/api/codegen/generate").json()
    files = {f["path"]: f["content"] for f in gen["codegen"]["files"]}
    main_cpp = files["src/main.cpp"]
    pio_ini = files["platformio.ini"]

    assert "#include <DHT.h>" in main_cpp
    assert "#include <WiFi.h>" in main_cpp
    assert "DHT dht_4(PIN_LED_EXTERNO, DHT22);" in main_cpp
    assert "dht_4.begin();" in main_cpp
    assert 'WiFi.begin("LabIoT", "secret");' in main_cpp
    assert "Serial.println(dht_4.readTemperature());" in main_cpp
    assert "adafruit/DHT sensor library@^1.4.6" in pio_ini


def test_kicad_symbol_import_and_package_export_zip(tmp_path: Path) -> None:
    client = _client(tmp_path)

    res = client.post(
        "/api/importers/kicad-sym",
        files={"file": ("sensors.kicad_sym", SAMPLE_KICAD_SYM.encode("utf-8"), "text/plain")},
    )
    assert res.status_code == 200
    pkg = res.json()
    assert pkg["trust_level"] == "untrusted"
    assert pkg["loaded_components"] == ["kicad.bme280-i2c"]

    comps = client.get("/api/components").json()
    bme = next(c for c in comps if c["id"] == "kicad.bme280-i2c")
    assert bme["provenance"]["verification_status"] == "unverified"
    assert "sensors.kicad_sym" in bme["provenance"]["source"]
    term_kinds = {t["kind"] for t in bme["terminals"]}
    assert {"power", "gnd", "i2c_sda", "i2c_scl"}.issubset(term_kinds)

    # Export package as portable .zip
    zres = client.get("/api/packages/espressif.esp32-s3-devkitc-1/export-zip")
    assert zres.status_code == 200
    assert zres.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zres.content), "r") as zf:
        assert "package.json" in zf.namelist()
        assert "boards/esp32-s3-devkitc-1.json" in zf.namelist()
