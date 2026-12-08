"""HTTP integration tests for the FastAPI backend."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from esp_ide.api.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_api_workspace_gpio_update_and_validation(tmp_path: Path) -> None:
    app = create_app(
        builtin_packages_dir=REPO_ROOT / "packages",
        user_packages_dir=tmp_path / "user_packages",
        frontend_dist_dir=tmp_path / "no_dist",
    )
    client = TestClient(app)

    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["boards_loaded"] >= 1

    ws = client.get("/api/workspace").json()
    assert ws["board"]["id"] == "doit.esp32-devkit-v1-30pin"
    assert ws["mcu"]["id"] == "espressif.esp32-wroom-32"
    assert ws["validation"]["valid"] is True

    # Configure input-only GPIO34 as PWM -> must trigger validation error
    updated = client.put(
        "/api/project/gpios/34",
        json={"mode": "pwm", "alias": "MOTOR_ERR"},
    ).json()
    assert updated["validation"]["valid"] is False
    assert any(
        d["code"] == "ERR_GPIO_INPUT_ONLY" and d["gpio"] == 34
        for d in updated["validation"]["diagnostics"]
    )

    # Fix GPIO34 to ADC -> valid again
    fixed = client.put(
        "/api/project/gpios/34",
        json={"mode": "adc", "alias": "SENSOR_UMIDADE"},
    ).json()
    assert fixed["validation"]["valid"] is True

    # Export JSON
    exported = client.get("/api/project/export")
    assert exported.status_code == 200
    assert exported.json()["gpios"]["34"]["alias"] == "SENSOR_UMIDADE"
