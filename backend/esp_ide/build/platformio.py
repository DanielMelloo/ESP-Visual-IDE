"""PlatformIO CLI integration: environment detection, serial port discovery, compile/upload, and GCC error mapping."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from pydantic import BaseModel, Field

from esp_ide.codegen import CodegenResult
from esp_ide.codegen.cpp_generator import materialize_codegen_to_dir

GCC_DIAG_RE = re.compile(
    r"(?P<file>[A-Za-z0-9_./\\-]+\.(?:cpp|c|h|hpp|ino)):(?P<line>\d+):(?P<col>\d+):\s*(?P<sev>fatal error|error|warning|note):\s*(?P<msg>.+)"
)


class PlatformIOStatus(BaseModel):
    available: bool
    executable: str | None = None
    version: str | None = None
    install_hint: str = (
        "Instale o PlatformIO Core CLI (pip install platformio) ou adicione 'pio' ao PATH."
    )


class SerialPortInfo(BaseModel):
    port: str
    description: str = ""
    hwid: str = ""


class CompilerDiagnostic(BaseModel):
    file: str
    line: int
    column: int
    severity: str
    message: str
    source_block: str | None = None


class BuildResult(BaseModel):
    action: str = Field(..., description="compile or upload")
    success: bool
    exit_code: int
    command: list[str] = Field(default_factory=list)
    build_dir: str
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    diagnostics: list[CompilerDiagnostic] = Field(default_factory=list)


def find_platformio_executable() -> str | None:
    """Locate PlatformIO CLI across PATH, venv Scripts, and standard ~/.platformio paths."""
    for name in ("pio", "platformio"):
        found = shutil.which(name)
        if found:
            return found

    candidates = [
        Path(sys.executable).parent / "pio.exe",
        Path(sys.executable).parent / "pio",
        Path.home() / ".platformio" / "penv" / "Scripts" / "pio.exe",
        Path.home() / ".platformio" / "penv" / "bin" / "pio",
    ]
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def detect_platformio() -> PlatformIOStatus:
    exe = find_platformio_executable()
    if exe is None:
        return PlatformIOStatus(available=False)
    try:
        proc = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        ver = (proc.stdout or proc.stderr).strip() or None
        return PlatformIOStatus(available=(proc.returncode == 0), executable=exe, version=ver)
    except Exception:  # noqa: BLE001
        return PlatformIOStatus(available=False, executable=exe)


def list_serial_ports() -> list[SerialPortInfo]:
    """List USB/Serial ports via PlatformIO CLI, pyserial, or Windows Registry fallback."""
    exe = find_platformio_executable()
    if exe is not None:
        try:
            proc = subprocess.run(
                [exe, "device", "list", "--serial", "--json-output"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                raw = json.loads(proc.stdout)
                return [
                    SerialPortInfo(
                        port=str(item.get("port", "")),
                        description=str(item.get("description", "")),
                        hwid=str(item.get("hwid", "")),
                    )
                    for item in raw
                    if item.get("port")
                ]
        except Exception:  # noqa: BLE001
            pass

    # Fallback 1: pyserial if installed
    try:
        from serial.tools import list_ports  # type: ignore[import-not-found]

        return [
            SerialPortInfo(
                port=p.device,
                description=p.description or "",
                hwid=p.hwid or "",
            )
            for p in list_ports.comports()
        ]
    except Exception:  # noqa: BLE001
        pass

    # Fallback 2: Windows Registry SERIALCOMM (zero external deps)
    if os.name == "nt":
        try:
            import winreg

            ports: list[SerialPortInfo] = []
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM"
            ) as key:
                idx = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, idx)
                        ports.append(SerialPortInfo(port=str(value), description=str(name)))
                        idx += 1
                    except OSError:
                        break
            return sorted(ports, key=lambda p: p.port)
        except Exception:  # noqa: BLE001
            pass

    return []


def parse_gcc_diagnostics(
    output: str,
    main_cpp_source_map: dict[int, str],
) -> list[CompilerDiagnostic]:
    """Extract GCC/G++ errors & warnings and map line numbers back to visual blocks."""
    diags: list[CompilerDiagnostic] = []
    for raw_line in output.splitlines():
        match = GCC_DIAG_RE.search(raw_line)
        if not match:
            continue
        file_norm = match.group("file").replace("\\", "/")
        line_num = int(match.group("line"))
        col_num = int(match.group("col"))
        sev_raw = match.group("sev")
        sev = "error" if "error" in sev_raw else ("warning" if sev_raw == "warning" else "info")
        source_block: str | None = None
        if file_norm.endswith("src/main.cpp") or file_norm == "main.cpp":
            source_block = main_cpp_source_map.get(line_num)
        diags.append(
            CompilerDiagnostic(
                file=file_norm,
                line=line_num,
                column=col_num,
                severity=sev,
                message=match.group("msg").strip(),
                source_block=source_block,
            )
        )
    return diags


def run_platformio_action(
    codegen_result: CodegenResult,
    build_dir: Path,
    action: str = "compile",
    upload_port: str | None = None,
    timeout_s: int = 180,
) -> BuildResult:
    """Materialize generated C++ into build_dir and invoke PlatformIO CLI to compile or upload."""
    materialized = materialize_codegen_to_dir(codegen_result, build_dir)
    main_map: dict[int, str] = {}
    for gf in codegen_result.files:
        if gf.path == "src/main.cpp":
            main_map = gf.source_block_map
            break

    exe = find_platformio_executable()
    if exe is None:
        return BuildResult(
            action=action,
            success=False,
            exit_code=127,
            command=["pio", "run"],
            build_dir=str(materialized),
            stderr=(
                "PlatformIO CLI ('pio') não encontrado neste computador.\n"
                "Os arquivos C++ e platformio.ini foram gerados com sucesso em:\n"
                f"  {materialized}\n\n"
                "Para compilar/enviar firmware pela IDE, instale o PlatformIO Core:\n"
                "  pip install platformio\n"
            ),
        )

    cmd = [exe, "run", "--project-dir", str(materialized)]
    if action == "upload":
        cmd.extend(["--target", "upload"])
        if upload_port:
            cmd.extend(["--upload-port", upload_port])

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        duration_ms = int((time.monotonic() - t0) * 1000)
        combined = f"{proc.stdout}\n{proc.stderr}"
        diags = parse_gcc_diagnostics(combined, main_map)
        return BuildResult(
            action=action,
            success=(proc.returncode == 0),
            exit_code=proc.returncode,
            command=cmd,
            build_dir=str(materialized),
            stdout=proc.stdout,
            stderr=proc.stderr,
            duration_ms=duration_ms,
            diagnostics=diags,
        )
    except subprocess.TimeoutExpired as exc:
        duration_ms = int((time.monotonic() - t0) * 1000)
        return BuildResult(
            action=action,
            success=False,
            exit_code=124,
            command=cmd,
            build_dir=str(materialized),
            stdout=str(exc.stdout or ""),
            stderr=f"Tempo limite excedido ({timeout_s}s) durante execução do PlatformIO.",
            duration_ms=duration_ms,
        )
