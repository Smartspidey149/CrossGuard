from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from core.models import RiskEvent
from reporting.event_logger import EventLogger
from reporting.report_exporter import export_events


class ReportingTests(unittest.TestCase):
    def test_session_event_log_and_multi_session_export(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            session = root / "events" / "session-1"
            logger = EventLogger(session / "events.csv", session / "tracking.csv")
            event = RiskEvent(
                event_id="event-1",
                timestamp="2026-12-16T12:00:00+05:30",
                event_type="start",
                risk_level="CAUTION",
                track_ids=(4, 9),
                object_classes=("person", "motorcycle"),
                closest_approach_px=12.5,
                closest_approach_ratio=0.02,
                time_to_closest_approach_s=0.8,
                zone_entry_time_s=None,
                source="Camera 0",
                description="Potential interaction",
            )
            logger.log_event(event)
            output = root / "report.csv"
            self.assertEqual(export_events(root / "events", output), 1)
            with output.open("r", newline="", encoding="utf-8-sig") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(rows[0]["track_ids"], "4|9")
            self.assertEqual(rows[0]["risk_level"], "CAUTION")


if __name__ == "__main__":
    unittest.main()
