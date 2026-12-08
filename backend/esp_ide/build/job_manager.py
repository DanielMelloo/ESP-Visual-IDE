"""Asynchronous streaming build/upload job manager for PlatformIO CLI with live progress."""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from pydantic import BaseModel, Field

from esp_ide.build.platformio import (
    CompilerDiagnostic,
    find_platformio_executable,
    parse_gcc_diagnostics,
)
from esp_ide.codegen import CodegenResult
from esp_ide.codegen.cpp_generator import materialize_codegen_to_dir

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
UPLOAD_PCT_RE = re.compile(r"\((\d{1,3})\s*%\)")
RAM_FLASH_RE = re.compile(r"^(RAM|Flash):\s*\[.*?\]\s*([\d.]+%.*)$")


class BuildJobStatus(BaseModel):
    job_id: int = 0
    status: str = Field(
        default="idle",
        description="idle, running, success, failed, blocked, cancelled",
    )
    action: str = Field(default="compile", description="compile or upload")
    stage: str = "Pronto para compilar"
    progress_pct: int = Field(default=0, ge=0, le=100)
    exit_code: int | None = None
    command: list[str] = Field(default_factory=list)
    build_dir: str = ""
    elapsed_ms: int = 0
    error_summary: str | None = None
    memory_summary: list[str] = Field(default_factory=list)
    lines: list[str] = Field(default_factory=list)
    diagnostics: list[CompilerDiagnostic] = Field(default_factory=list)


class BuildJobManager:
    """Runs PlatformIO compile/upload in a background thread and streams live logs & progress."""

    def __init__(self, max_lines: int = 1200) -> None:
        self._lock = threading.Lock()
        self._lines: deque[str] = deque(maxlen=max_lines)
        self._job_id = 0
        self._status = "idle"
        self._action = "compile"
        self._stage = "Pronto para compilar"
        self._progress_pct = 0
        self._exit_code: int | None = None
        self._command: list[str] = []
        self._build_dir = ""
        self._started_at: float | None = None
        self._finished_ms = 0
        self._error_summary: str | None = None
        self._memory_summary: list[str] = []
        self._diagnostics: list[CompilerDiagnostic] = []
        self._proc: subprocess.Popen[str] | None = None
        self._cancel_requested = False
        self._compile_hits = 0

    def status(self) -> BuildJobStatus:
        with self._lock:
            elapsed = (
                int((time.monotonic() - self._started_at) * 1000)
                if self._status == "running" and self._started_at is not None
                else self._finished_ms
            )
            return BuildJobStatus(
                job_id=self._job_id,
                status=self._status,
                action=self._action,
                stage=self._stage,
                progress_pct=self._progress_pct,
                exit_code=self._exit_code,
                command=list(self._command),
                build_dir=self._build_dir,
                elapsed_ms=elapsed,
                error_summary=self._error_summary,
                memory_summary=list(self._memory_summary),
                lines=list(self._lines),
                diagnostics=list(self._diagnostics),
            )

    def fail_immediately(
        self,
        action: str,
        status: str,
        stage: str,
        error_summary: str,
        build_dir: str,
        exit_code: int = 2,
        extra_lines: list[str] | None = None,
    ) -> BuildJobStatus:
        with self._lock:
            self._job_id += 1
            self._status = status
            self._action = action
            self._stage = stage
            self._progress_pct = 0
            self._exit_code = exit_code
            self._command = []
            self._build_dir = build_dir
            self._started_at = None
            self._finished_ms = 0
            self._error_summary = error_summary
            self._memory_summary = []
            self._diagnostics = []
            self._lines.clear()
            self._lines.append(f"[ERRO] {error_summary}")
            for ln in extra_lines or []:
                self._lines.append(ln)
        return self.status()

    def start(
        self,
        codegen_result: CodegenResult,
        build_dir: Path,
        action: str = "compile",
        upload_port: str | None = None,
        existing_project_dir: Path | None = None,
    ) -> BuildJobStatus:
        with self._lock:
            if self._status == "running":
                return self.status()

        main_map: dict[int, str] = {}
        for gf in codegen_result.files:
            if gf.path == "src/main.cpp":
                main_map = gf.source_block_map
                break

        if existing_project_dir is not None and (existing_project_dir / "platformio.ini").is_file():
            target_dir = existing_project_dir.resolve()
        else:
            target_dir = materialize_codegen_to_dir(codegen_result, build_dir)

        exe = find_platformio_executable()
        if exe is None:
            return self.fail_immediately(
                action=action,
                status="failed",
                stage="PlatformIO CLI não encontrado",
                error_summary="PlatformIO CLI ('pio') não encontrado neste computador.",
                build_dir=str(target_dir),
                exit_code=127,
                extra_lines=[
                    f"Arquivos gerados em: {target_dir}",
                    "Instale com: pip install platformio (ou via extensão PlatformIO do VS Code).",
                ],
            )

        cmd = [exe, "run", "--project-dir", str(target_dir)]
        if action == "upload":
            cmd.extend(["--target", "upload"])
            if upload_port:
                cmd.extend(["--upload-port", upload_port])

        with self._lock:
            self._job_id += 1
            self._status = "running"
            self._action = action
            self._stage = "Iniciando PlatformIO..."
            self._progress_pct = 5
            self._exit_code = None
            self._command = cmd
            self._build_dir = str(target_dir)
            self._started_at = time.monotonic()
            self._finished_ms = 0
            self._error_summary = None
            self._memory_summary = []
            self._diagnostics = []
            self._lines.clear()
            self._cancel_requested = False
            self._compile_hits = 0
            self._lines.append(f"$ {' '.join(cmd)}")
            self._lines.append(f"[INFO] Diretório do projeto: {target_dir}")

        thread = threading.Thread(
            target=self._run_worker,
            args=(cmd, main_map, action),
            daemon=True,
        )
        thread.start()
        return self.status()

    def cancel(self) -> BuildJobStatus:
        with self._lock:
            self._cancel_requested = True
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
                else:
                    proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            if self._status == "running":
                self._status = "cancelled"
                self._stage = "Cancelado pelo usuário"
                self._error_summary = "Compilação/upload cancelado pelo usuário."
                self._lines.append("[INFO] Processo cancelado pelo usuário.")
                if self._started_at is not None:
                    self._finished_ms = int((time.monotonic() - self._started_at) * 1000)
        return self.status()

    def _update_progress_from_line(self, clean_line: str, action: str) -> None:
        low = clean_line.lower()
        ram_match = RAM_FLASH_RE.match(clean_line.strip())
        if ram_match:
            summary_str = f"{ram_match.group(1)}: {ram_match.group(2)}"
            if summary_str not in self._memory_summary:
                self._memory_summary.append(summary_str)

        if "processing " in low:
            self._stage = "Lendo configuração PlatformIO..."
            self._progress_pct = max(self._progress_pct, 12)
        elif "library manager" in low or "dependency graph" in low or "installing " in low:
            self._stage = "Resolvendo bibliotecas e dependências..."
            self._progress_pct = max(self._progress_pct, 25)
        elif "compiling " in low:
            self._compile_hits += 1
            self._stage = f"Compilando módulos C/C++ ({self._compile_hits})..."
            est = min(72, 30 + self._compile_hits * 2)
            self._progress_pct = max(self._progress_pct, est)
        elif "archiving " in low:
            self._stage = "Empacotando bibliotecas estáticas..."
            self._progress_pct = max(self._progress_pct, 76)
        elif "linking " in low:
            self._stage = "Linkando firmware (.elf)..."
            self._progress_pct = max(self._progress_pct, 84)
        elif "building " in low and "firmware.bin" in low:
            self._stage = "Gerando imagem firmware.bin..."
            self._progress_pct = max(self._progress_pct, 92 if action == "compile" else 75)
        elif "connecting" in low and action == "upload":
            self._stage = "Conectando ao ESP via USB..."
            self._progress_pct = max(self._progress_pct, 80)
        elif "writing at 0x" in low and action == "upload":
            m_pct = UPLOAD_PCT_RE.search(clean_line)
            if m_pct:
                up_pct = int(m_pct.group(1))
                self._stage = f"Gravando flash do ESP ({up_pct}%)..."
                self._progress_pct = max(self._progress_pct, 80 + int(up_pct * 0.19))

    def _run_worker(self, cmd: list[str], main_map: dict[int, str], action: str) -> None:
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PLATFORMIO_SETTING_ENABLE_TELEMETRY"] = "No"
        env["NO_COLOR"] = "1"

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
            )
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._status = "failed"
                self._stage = "Erro ao iniciar PlatformIO"
                self._exit_code = -1
                self._error_summary = f"Falha ao executar PlatformIO: {exc}"
                self._lines.append(f"[ERRO] {exc}")
                if self._started_at is not None:
                    self._finished_ms = int((time.monotonic() - self._started_at) * 1000)
            return

        with self._lock:
            self._proc = proc

        assert proc.stdout is not None
        for raw_line in proc.stdout:
            clean = ANSI_RE.sub("", raw_line).rstrip("\r\n")
            with self._lock:
                self._lines.append(clean)
                self._update_progress_from_line(clean, action)

        exit_code = proc.wait()

        with self._lock:
            self._proc = None
            if self._started_at is not None:
                self._finished_ms = int((time.monotonic() - self._started_at) * 1000)

            if self._cancel_requested:
                self._status = "cancelled"
                self._exit_code = exit_code
                return

            full_log = "\n".join(self._lines)
            self._diagnostics = parse_gcc_diagnostics(full_log, main_map)
            self._exit_code = exit_code

            if exit_code == 0:
                self._status = "success"
                self._progress_pct = 100
                self._stage = (
                    "Upload concluído com sucesso!"
                    if action == "upload"
                    else "Compilação concluída com sucesso!"
                )
                self._error_summary = None
            else:
                self._status = "failed"
                self._stage = (
                    f"Upload falhou (exit {exit_code})"
                    if action == "upload"
                    else f"Compilação falhou (exit {exit_code})"
                )
                err_diags = [d for d in self._diagnostics if d.severity == "error"]
                if err_diags:
                    first = err_diags[0]
                    self._error_summary = (
                        f"{len(err_diags)} erro(s) de compilação C++ — "
                        f"{first.file}:{first.line}: {first.message}"
                    )
                else:
                    # Find last meaningful error line in PlatformIO output
                    err_line = next(
                        (
                            ln
                            for ln in reversed(self._lines)
                            if any(
                                k in ln.lower()
                                for k in ("error", "failed", "could not open port", "no serial", "fatal", "***")
                            )
                        ),
                        f"Processo PlatformIO retornou código {exit_code}. Verifique o log abaixo.",
                    )
                    self._error_summary = err_line
