from __future__ import annotations

import csv
from pathlib import Path

from reporting.event_logger import EVENT_FIELDS


def export_events(sessions_dir: Path, destination: Path) -> int:
    event_files = sorted(sessions_dir.glob("*/events.csv"))
    if not event_files:
        raise FileNotFoundError(f"No session event CSVs found under {sessions_dir}")

    rows = []
    for event_file in event_files:
        with event_file.open("r", newline="", encoding="utf-8-sig") as file:
            rows.extend(csv.DictReader(file))
    with destination.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=EVENT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def export_session_events(source: Path, destination: Path) -> int:
    if not source.is_file():
        raise FileNotFoundError(f"Session event report does not exist: {source}")
    with source.open("r", newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    with destination.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=EVENT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)
