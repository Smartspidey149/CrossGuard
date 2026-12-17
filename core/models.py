from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Detection:
    class_id: int
    class_name: str
    confidence: float
    bbox: tuple[float, float, float, float]
    track_id: int | None


@dataclass(frozen=True)
class TrackObservation:
    track_id: int
    class_id: int
    class_name: str
    confidence: float
    bbox: tuple[float, float, float, float]
    position: tuple[float, float]
    velocity: tuple[float, float]
    timestamp: float
    history: tuple[tuple[float, float, float], ...]


@dataclass(frozen=True)
class RiskEvent:
    event_id: str
    timestamp: str
    event_type: str
    risk_level: str
    track_ids: tuple[int, ...]
    object_classes: tuple[str, ...]
    closest_approach_px: float | None
    closest_approach_ratio: float | None
    time_to_closest_approach_s: float | None
    zone_entry_time_s: float | None
    source: str
    description: str


@dataclass(frozen=True)
class RiskAssessment:
    state: str
    active_interactions: int
    closest_approach_ratio: float | None
    time_to_closest_approach_s: float | None
    events: tuple[RiskEvent, ...]
