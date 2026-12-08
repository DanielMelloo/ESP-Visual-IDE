"""Lightweight thread-safe Serial Monitor manager for live ESP32 UART communication."""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any
from pydantic import BaseModel, Field


class SerialLogLine(BaseModel):
    id: int
    timestamp: str
    direction: str = Field(..., description="rx, tx, or system")
    text: str


class SerialStatus(BaseModel):
    connected: bool
    port: str | None = None
    baud_rate: int = 115200
    backend: str | None = None
    error: str | None = None
    lines: list[SerialLogLine] = Field(default_factory=list)


class SerialMonitorManager:
    """Manages an optional serial connection (via pyserial) with an in-memory ring buffer."""

    def __init__(self, max_lines: int = 400) -> None:
        self._lock = threading.Lock()
        self._lines: deque[SerialLogLine] = deque(maxlen=max_lines)
        self._next_id = 1
        self._connected = False
        self._port: str | None = None
        self._baud_rate = 115200
        self._error: str | None = None
        self._serial_handle: Any = None
        self._stop_event = threading.Event()
        self._reader_thread: threading.Thread | None = None

    def _append(self, direction: str, text: str) -> None:
        with self._lock:
            self._lines.append(
                SerialLogLine(
                    id=self._next_id,
                    timestamp=datetime.now(timezone.utc).strftime("%H:%M:%S"),
                    direction=direction,
                    text=text,
                )
            )
            self._next_id += 1

    def status(self) -> SerialStatus:
        with self._lock:
            return SerialStatus(
                connected=self._connected,
                port=self._port,
                baud_rate=self._baud_rate,
                backend="pyserial" if self._serial_handle is not None else None,
                error=self._error,
                lines=list(self._lines),
            )

    def clear(self) -> SerialStatus:
        with self._lock:
            self._lines.clear()
        return self.status()

    def connect(self, port: str, baud_rate: int = 115200) -> SerialStatus:
        self.disconnect()
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError:
            with self._lock:
                self._error = (
                    "Pacote 'pyserial' não instalado no ambiente Python. "
                    "Instale com: pip install pyserial"
                )
            self._append("system", self._error or "")
            return self.status()

        try:
            handle = serial.Serial(port=port, baudrate=baud_rate, timeout=0.2)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._error = f"Falha ao abrir porta {port}: {exc}"
            self._append("system", self._error)
            return self.status()

        with self._lock:
            self._serial_handle = handle
            self._connected = True
            self._port = port
            self._baud_rate = baud_rate
            self._error = None
            self._stop_event.clear()

        self._append("system", f"Conectado a {port} @ {baud_rate} bps.")
        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._reader_thread.start()
        return self.status()

    def _read_loop(self) -> None:
        while not self._stop_event.is_set():
            handle = self._serial_handle
            if handle is None:
                break
            try:
                raw = handle.readline()
                if raw:
                    decoded = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    self._append("rx", decoded)
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._error = f"Conexão serial encerrada: {exc}"
                    self._connected = False
                self._append("system", self._error)
                break
            time.sleep(0.02)

    def send(self, text: str) -> SerialStatus:
        handle = self._serial_handle
        if not self._connected or handle is None:
            with self._lock:
                self._error = "Monitor serial não conectado."
            return self.status()
        try:
            payload = (text + "\n").encode("utf-8")
            handle.write(payload)
            self._append("tx", text)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._error = f"Erro ao enviar dados: {exc}"
            self._append("system", self._error)
        return self.status()

    def disconnect(self) -> SerialStatus:
        self._stop_event.set()
        handle = self._serial_handle
        with self._lock:
            self._serial_handle = None
            was_connected = self._connected
            prev_port = self._port
            self._connected = False
        if handle is not None:
            try:
                handle.close()
            except Exception:  # noqa: BLE001
                pass
        if was_connected and prev_port:
            self._append("system", f"Desconectado de {prev_port}.")
        return self.status()
