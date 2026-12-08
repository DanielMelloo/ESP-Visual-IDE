"""Tests for opening/importing existing ESP projects (PlatformIO, Arduino .ino, .zip) and exporting folders."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from esp_ide.api.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _client(tmp_path: Path) -> TestClient:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_pkgs",
        frontend_dist_dir=tmp_path / "no_dist",
        build_workspace_dir=tmp_path / "builds",
    )
    return TestClient(app)


def test_import_existing_platformio_project_from_cpp_without_json(tmp_path: Path) -> None:
    client = _client(tmp_path)
    example_dir = REPO_ROOT / "examples" / "esp32-monitor-estufa"

    res = client.post(
        "/api/project/import-esp",
        json={"path": str(example_dir), "prefer_espide_json": False},
    )
    assert res.status_code == 200
    body = res.json()
    report = body["report"]
    ws = body["workspace"]

    assert report["source_format"] == "platformio"
    assert report["detected_board_id"] == "doit.esp32-devkit-v1-30pin"
    assert set(report["detected_pins"]).issuperset({2, 4, 18, 32})
    assert set(report["detected_variables"]).issuperset(
        {"intervalo_leitura_ms", "temperatura_c", "umidade_solo", "limite_temp_c"}
    )
    assert ws["validation"]["valid"] is True
    assert ws["project"]["gpios"]["2"]["alias"] == "LED_STATUS"
    assert ws["project"]["gpios"]["4"]["mode"] == "digital_in"
    assert ws["project"]["gpios"]["4"]["pull"] == "pull_up"
    assert ws["project"]["gpios"]["18"]["mode"] == "pwm"
    assert ws["project"]["gpios"]["32"]["mode"] == "adc"
    assert any(n["type"] == "module.dht.begin" for n in ws["project"]["graphs"]["setup"]["nodes"])
    assert any(n["type"] == "module.dht.read_temp" for n in ws["project"]["graphs"]["loop"]["nodes"])


def test_import_existing_arduino_ino_file_and_upload(tmp_path: Path) -> None:
    client = _client(tmp_path)
    ino_path = REPO_ROOT / "examples" / "arduino-blink-esp32" / "arduino-blink-esp32.ino"

    # 1. Import by path
    r1 = client.post("/api/project/import-esp", json={"path": str(ino_path)})
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["report"]["source_format"] == "arduino"
    assert set(b1["report"]["detected_pins"]) == {2, 18}
    assert b1["workspace"]["project"]["gpios"]["18"]["pull"] == "pull_up"
    assert b1["workspace"]["validation"]["valid"] is True

    # 2. Import by file upload
    r2 = client.post(
        "/api/project/import-esp-upload",
        files={"file": ("arduino-blink-esp32.ino", ino_path.read_bytes(), "text/plain")},
    )
    assert r2.status_code == 200
    assert r2.json()["workspace"]["validation"]["valid"] is True


def test_import_existing_esp8266_platformio_zip_detects_board_and_wifi(tmp_path: Path) -> None:
    client = _client(tmp_path)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "nodemcu-wifi/platformio.ini",
            "[env:nodemcuv2]\nplatform = espressif8266\nboard = nodemcuv2\nframework = arduino\n",
        )
        zf.writestr(
            "nodemcu-wifi/src/main.cpp",
            """#include <Arduino.h>
#include <ESP8266WiFi.h>

void setup() {
  Serial.begin(115200);
  pinMode(D4, OUTPUT);
  WiFi.begin("CasaNet", "senha123");
}

void loop() {
  digitalWrite(D4, LOW);
  delay(1000);
}
""",
        )

    res = client.post(
        "/api/project/import-esp-upload",
        files={"file": ("nodemcu-wifi.zip", buf.getvalue(), "application/zip")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["report"]["detected_board_id"] == "nodemcu.esp8266-v2-30pin"
    assert body["workspace"]["project"]["features"]["wifi_enabled"] is True
    assert 2 in body["report"]["detected_pins"]  # D4 -> GPIO2 on NodeMCU
    assert any(
        n["type"] == "module.wifi.connect"
        for n in body["workspace"]["project"]["graphs"]["setup"]["nodes"]
    )


def test_export_esp_folder_writes_platformio_and_espide_json(tmp_path: Path) -> None:
    client = _client(tmp_path)
    out_dir = tmp_path / "meu_esp32"

    res = client.post(
        "/api/project/export-esp-folder",
        json={"path": str(out_dir), "include_espide_json": True},
    )
    assert res.status_code == 200
    data = res.json()
    assert (out_dir / "platformio.ini").is_file()
    assert (out_dir / "include" / "pins.h").is_file()
    assert (out_dir / "src" / "main.cpp").is_file()
    assert data["espide_json_path"] is not None
    assert Path(data["espide_json_path"]).is_file()


def test_import_multifile_platformio_project_with_src_headers_uart_and_functions(tmp_path: Path) -> None:
    client = _client(tmp_path)
    proj_dir = tmp_path / "RideOS" / "Esp"
    (proj_dir / "src").mkdir(parents=True)

    (proj_dir / "platformio.ini").write_text(
        "[platformio]\ndefault_envs = esp32dev\n\n[env:esp32dev]\nplatform = espressif32\nboard = esp32dev\nframework = arduino\nlib_deps =\n    dfrobot/DFRobotDFPlayerMini@^1.0.6\n",
        encoding="utf-8",
    )
    (proj_dir / "src" / "config.h").write_text(
        "const int PIN_DF_RX = 19;\nconst int PIN_DF_TX = 18;\nconst int PIN_BOTAO_21 = 21;\nconst int PIN_LED = 2;\nconst int VOLUME_INICIAL = 25;\nconst char* const WIFI_AP_SSID = \"MT-03 AP\";\n",
        encoding="utf-8",
    )
    (proj_dir / "src" / "hw.cpp").write_text(
        "#include \"config.h\"\nvoid inicializarHardware() {\n  int localTemp = 99;\n  pinMode(PIN_BOTAO_21, INPUT_PULLUP);\n  pinMode(PIN_LED, OUTPUT);\n}\nvoid tratarBotao() {\n  digitalWrite(PIN_LED, HIGH);\n}\n",
        encoding="utf-8",
    )
    (proj_dir / "src" / "audio.cpp").write_text(
        "#include \"config.h\"\nvoid inicializarAudio() {\n  dfSerial.begin(9600, SERIAL_8N1, PIN_DF_RX, PIN_DF_TX);\n}\n",
        encoding="utf-8",
    )
    (proj_dir / "src" / "main.cpp").write_text(
        "#include <Arduino.h>\n#include <WiFi.h>\n#include \"config.h\"\nvoid setup() {\n  Serial.begin(115200);\n  inicializarHardware();\n  inicializarAudio();\n}\nvoid loop() {\n  tratarBotao();\n}\n",
        encoding="utf-8",
    )

    res = client.post("/api/project/import-esp", json={"path": str(proj_dir)})
    assert res.status_code == 200
    body = res.json()
    rep = body["report"]
    ws = body["workspace"]

    assert rep["project_name"] == "RideOS (Esp)"
    assert set(rep["detected_pins"]) == {2, 18, 19, 21}
    assert "VOLUME_INICIAL" in rep["detected_variables"]
    assert "WIFI_AP_SSID" in rep["detected_variables"]
    assert "localTemp" not in rep["detected_variables"]
    assert ws["project"]["gpios"]["18"]["mode"] == "uart_tx"
    assert ws["project"]["gpios"]["19"]["mode"] == "uart_rx"
    assert ws["project"]["gpios"]["21"]["pull"] == "pull_up"
    assert "inicializarHardware" in rep["detected_functions"]
    assert "tratarBotao" in rep["detected_functions"]
    assert ws["validation"]["valid"] is True
    assert any(c["component_id"] == "generic.push-button" for c in ws["project"]["components"])
