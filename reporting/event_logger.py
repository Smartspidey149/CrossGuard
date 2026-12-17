from __future__ import annotations

import csv
import json
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any

from core.models import RiskEvent, TrackObservation


EVENT_FIELDS = (
    "event_id",
    "timestamp",
    "event_type",
    "risk_level",
    "track_ids",
    "object_classes",
    "closest_approach_px",
    "closest_approach_ratio",
    "time_to_closest_approach_s",
    "zone_entry_time_s",
    "source",
    "description",
)
TRACK_FIELDS = (
    "timestamp",
    "track_id",
    "class_id",
    "class_name",
    "confidence",
    "x1",
    "y1",
    "x2",
    "y2",
    "ground_x",
    "ground_y",
    "velocity_x_px_s",
    "velocity_y_px_s",
    "source",
)


class EventLogger:
    def __init__(self, events_path: Path, tracks_path: Path) -> None:
        self.events_path = events_path
        self.tracks_path = tracks_path
        self._lock = threading.Lock()
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        self.tracks_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_header(self.events_path, EVENT_FIELDS)
        self._ensure_header(self.tracks_path, TRACK_FIELDS)

    @staticmethod
    def _ensure_header(path: Path, fields: tuple[str, ...]) -> None:
        if not path.exists() or path.stat().st_size == 0:
            with path.open("w", newline="", encoding="utf-8-sig") as file:
                csv.DictWriter(file, fieldnames=fields).writeheader()

    def log_event(self, event: RiskEvent) -> None:
        row = asdict(event)
        row["track_ids"] = "|".join(str(value) for value in event.track_ids)
        row["object_classes"] = "|".join(event.object_classes)
        with self._lock, self.events_path.open("a", newline="", encoding="utf-8") as file:
            csv.DictWriter(file, fieldnames=EVENT_FIELDS).writerow(row)

    def log_tracks(
        self, tracks: list[TrackObservation], timestamp: str, source: str
    ) -> None:
        rows: list[dict[str, Any]] = []
        for track in tracks:
            x1, y1, x2, y2 = track.bbox
            rows.append(
                {
                    "timestamp": timestamp,
                    "track_id": track.track_id,
                    "class_id": track.class_id,
                    "class_name": track.class_name,
                    "confidence": round(track.confidence, 4),
                    "x1": round(x1, 2),
                    "y1": round(y1, 2),
                    "x2": round(x2, 2),
                    "y2": round(y2, 2),
                    "ground_x": round(track.position[0], 2),
                    "ground_y": round(track.position[1], 2),
                    "velocity_x_px_s": round(track.velocity[0], 2),
                    "velocity_y_px_s": round(track.velocity[1], 2),
                    "source": source,
                }
            )
        if rows:
            with self._lock, self.tracks_path.open(
                "a", newline="", encoding="utf-8"
            ) as file:
                csv.DictWriter(file, fieldnames=TRACK_FIELDS).writerows(rows)

    def save_summary(self, summary_path: Path, summary: dict[str, Any]) -> None:
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
