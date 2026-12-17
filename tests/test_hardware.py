from __future__ import annotations

import unittest
from unittest.mock import patch

from hardware.arduino_controller import ArduinoController, _automatic_port_candidates


class _FakeSerial:
    def __init__(self) -> None:
        self.writes: list[bytes] = []

    def write(self, payload: bytes) -> None:
        self.writes.append(payload)

    def flush(self) -> None:
        pass


class ArduinoControllerTests(unittest.TestCase):
    def test_state_commands_are_deduplicated(self) -> None:
        controller = ArduinoController()
        fake_serial = _FakeSerial()
        controller._serial = fake_serial
        controller._send_state("SAFE")
        controller._send_state("SAFE")
        controller._send_state("DANGER")
        self.assertEqual(fake_serial.writes, [b"SAFE\n", b"DANGER\n"])

    def test_automatic_detection_excludes_bluetooth_com_ports(self) -> None:
        with patch(
            "hardware.arduino_controller.available_serial_ports",
            return_value=[
                ("COM4", "Standard Serial over Bluetooth link"),
                ("COM9", "USB Serial Device"),
            ],
        ):
            self.assertEqual(_automatic_port_candidates(), ["COM9"])


if __name__ == "__main__":
    unittest.main()
