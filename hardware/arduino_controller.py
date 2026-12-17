from __future__ import annotations

import queue
import time

import serial
from PySide6 import QtCore
from serial.tools import list_ports


RISK_COMMANDS = {"SAFE", "CAUTION", "DANGER"}


def available_serial_ports() -> list[tuple[str, str]]:
    return [
        (port.device, port.description or port.device)
        for port in list_ports.comports()
    ]


def _automatic_port_candidates() -> list[str]:
    return [
        device
        for device, description in available_serial_ports()
        if "bluetooth" not in description.lower()
    ]


class ArduinoController(QtCore.QThread):
    status_changed = QtCore.Signal(str, str)
    acknowledgement = QtCore.Signal(str)
    error_occurred = QtCore.Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._commands: queue.Queue[tuple[str, object | None]] = queue.Queue()
        self._serial: serial.Serial | None = None
        self._selected_port: str | None = None
        self._desired_state = "SAFE"
        self._last_sent_state: str | None = None
        self._connected = False
        self._disconnect_requested = False
        self._last_reconnect_attempt = 0.0
        self._test_sequence: list[str] = []

    def connect_port(self, port: str | None = None) -> None:
        self._commands.put(("connect", port))

    def disconnect_port(self) -> None:
        self._commands.put(("disconnect", None))

    def set_risk_state(self, state: str) -> None:
        if state in RISK_COMMANDS:
            self._commands.put(("state", state))

    def test_hardware(self) -> None:
        self._commands.put(("test", None))

    def run(self) -> None:
        self.status_changed.emit("Disconnected", "")
        while not self.isInterruptionRequested():
            try:
                action, value = self._commands.get(timeout=0.2)
                self._handle(action, value)
            except queue.Empty:
                pass
            if (
                not self._connected
                and not self._disconnect_requested
                and time.monotonic() - self._last_reconnect_attempt >= 3.0
            ):
                self._open_selected_port()
            if self._connected and self._serial is not None:
                if self._test_sequence:
                    self._send_state(self._test_sequence.pop(0), force=True)
                    time.sleep(0.35)
                elif self._desired_state != self._last_sent_state:
                    self._send_state(self._desired_state)
                self._read_acknowledgement()
        self._close_serial()
        self.status_changed.emit("Disconnected", "")

    def _handle(self, action: str, value: object | None) -> None:
        if action == "connect":
            self._disconnect_requested = False
            self._selected_port = str(value) if value else None
            self._close_serial()
            self._open_selected_port()
        elif action == "disconnect":
            self._disconnect_requested = True
            self._selected_port = None
            self._test_sequence.clear()
            self._close_serial()
            self.status_changed.emit("Disconnected", "")
        elif action == "state" and isinstance(value, str):
            self._desired_state = value
        elif action == "test":
            self._test_sequence = ["SAFE", "CAUTION", "DANGER", "SAFE"]

    def _open_selected_port(self) -> None:
        self._last_reconnect_attempt = time.monotonic()
        candidates = (
            [self._selected_port]
            if self._selected_port
            else _automatic_port_candidates()
        )
        if not candidates:
            self.status_changed.emit("Arduino not detected", "")
            return
        for port in candidates:
            try:
                connection = serial.Serial(
                    port=port,
                    baudrate=9600,
                    timeout=0.15,
                    write_timeout=0.25,
                )
                time.sleep(1.0)
                connection.reset_input_buffer()
                self._serial = connection
                self._selected_port = port
                self._connected = True
                self._last_sent_state = None
                self.status_changed.emit("Connected", port)
                return
            except (serial.SerialException, OSError) as exc:
                self._close_serial()
                self.error_occurred.emit(f"Could not open {port}: {exc}")
        self.status_changed.emit("Disconnected; retrying", self._selected_port or "")

    def _send_state(self, state: str, force: bool = False) -> None:
        if self._serial is None:
            return
        if not force and state == self._last_sent_state:
            return
        try:
            self._serial.write(f"{state}\n".encode("ascii"))
            self._serial.flush()
            self._last_sent_state = state
        except (serial.SerialException, OSError, UnicodeError) as exc:
            self.error_occurred.emit(f"Arduino write failed: {exc}")
            self._close_serial()

    def _read_acknowledgement(self) -> None:
        if self._serial is None:
            return
        try:
            response = self._serial.readline().decode("utf-8", errors="replace").strip()
            if response:
                self.acknowledgement.emit(response)
        except (serial.SerialException, OSError) as exc:
            self.error_occurred.emit(f"Arduino read failed: {exc}")
            self._close_serial()

    def _close_serial(self) -> None:
        connection, self._serial = self._serial, None
        self._connected = False
        self._last_sent_state = None
        if connection is not None:
            try:
                connection.close()
            except (serial.SerialException, OSError) as exc:
                self.error_occurred.emit(f"Arduino close failed: {exc}")
