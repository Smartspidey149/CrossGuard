from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from config import RiskSettings
from core.models import RiskAssessment, RiskEvent, TrackObservation


RISK_ORDER = {"SAFE": 0, "CAUTION": 1, "DANGER": 2}
ROAD_CLASSES = {"person", "bicycle", "motorcycle", "car", "bus", "truck"}


@dataclass
class _PairState:
    event_id: str
    level: str = "SAFE"
    caution_count: int = 0
    danger_count: int = 0
    clear_count: int = 0
    missing_count: int = 0
    cpa_px: float | None = None
    cpa_ratio: float | None = None
    t_cpa: float | None = None
    zone_entry_time_s: float | None = None
    classes: tuple[str, ...] = ("", "")


class RiskEngine:
    """Experimental image-space interaction scoring; not a calibrated TTC model."""

    def __init__(self, settings: RiskSettings | None = None) -> None:
        self.settings = settings or RiskSettings()
        self._pairs: dict[tuple[int, int], _PairState] = {}

    def update(
        self,
        tracks: list[TrackObservation],
        frame_width: int,
        frame_height: int,
        source: str,
    ) -> RiskAssessment:
        diagonal = math.hypot(frame_width, frame_height)
        if diagonal <= 0:
            return RiskAssessment("SAFE", 0, None, None, ())
        by_id = {track.track_id: track for track in tracks}
        candidates: set[tuple[int, int]] = set()
        events: list[RiskEvent] = []
        metrics: list[tuple[float, float]] = []

        ordered = sorted(tracks, key=lambda track: track.track_id)
        for index, first in enumerate(ordered):
            for second in ordered[index + 1 :]:
                if not self._relevant(first.class_name, second.class_name):
                    continue
                pair = (first.track_id, second.track_id)
                state = self._pairs.setdefault(pair, _PairState(event_id=uuid.uuid4().hex[:12]))
                raw, cpa_px, cpa_ratio, t_cpa, zone_entry_time = self._classify(
                    first, second, diagonal, frame_width, frame_height
                )
                state.classes = (first.class_name, second.class_name)
                state.cpa_px, state.cpa_ratio, state.t_cpa = cpa_px, cpa_ratio, t_cpa
                state.zone_entry_time_s = zone_entry_time
                state.missing_count = 0
                if raw != "SAFE":
                    candidates.add(pair)
                    metrics.append((cpa_ratio, math.inf if t_cpa is None else t_cpa))
                    state.clear_count = 0
                    state.caution_count += 1
                    state.danger_count = state.danger_count + 1 if raw == "DANGER" else 0
                    if state.danger_count >= self.settings.danger_frames:
                        next_level = "DANGER"
                    elif state.caution_count >= self.settings.caution_frames:
                        next_level = "CAUTION"
                    else:
                        next_level = "SAFE"
                    if RISK_ORDER[next_level] > RISK_ORDER[state.level]:
                        event_type = "start" if state.level == "SAFE" else "update"
                        state.level = next_level
                        events.append(
                            self._event(
                                state, event_type, next_level, pair, source
                            )
                        )
                else:
                    state.caution_count = max(0, state.caution_count - 1)
                    state.danger_count = 0
                    state.clear_count += 1

        for pair, state in list(self._pairs.items()):
            if pair in candidates:
                continue
            if pair[0] not in by_id or pair[1] not in by_id:
                state.missing_count += 1
            if state.level != "SAFE" and (
                state.clear_count >= self.settings.release_frames
                or state.missing_count >= self.settings.missing_track_grace_frames
            ):
                events.append(self._event(state, "end", "SAFE", pair, source))
                state.level = "SAFE"
                state.event_id = uuid.uuid4().hex[:12]
                state.caution_count = 0
                state.danger_count = 0
            if state.level == "SAFE" and (
                state.missing_count >= self.settings.missing_track_grace_frames
                or (pair[0] not in by_id and pair[1] not in by_id)
            ):
                self._pairs.pop(pair, None)

        current_levels = [
            state.level for state in self._pairs.values() if state.level != "SAFE"
        ]
        overall = max(current_levels, key=lambda level: RISK_ORDER[level], default="SAFE")
        closest = min(metrics, default=None)
        return RiskAssessment(
            state=overall,
            active_interactions=len(current_levels),
            closest_approach_ratio=None if closest is None else closest[0],
            time_to_closest_approach_s=(
                None if closest is None or not math.isfinite(closest[1]) else closest[1]
            ),
            events=tuple(events),
        )

    def _classify(
        self,
        first: TrackObservation,
        second: TrackObservation,
        diagonal: float,
        frame_width: int,
        frame_height: int,
    ) -> tuple[str, float, float, float | None, float | None]:
        rx = second.position[0] - first.position[0]
        ry = second.position[1] - first.position[1]
        vx = second.velocity[0] - first.velocity[0]
        vy = second.velocity[1] - first.velocity[1]
        relative_speed_squared = vx * vx + vy * vy
        distance = math.hypot(rx, ry)
        speed_first = math.hypot(*first.velocity)
        speed_second = math.hypot(*second.velocity)
        if relative_speed_squared < 1e-6:
            t_cpa = None
            cpa_px = distance
        else:
            dot = rx * vx + ry * vy
            t_cpa = min(10.0, max(0.0, -dot / relative_speed_squared))
            cpa_px = math.hypot(rx + vx * t_cpa, ry + vy * t_cpa)
        cpa_ratio = cpa_px / diagonal
        zone_risk = self._classify_conflict_zone(
            first,
            second,
            frame_width,
            frame_height,
            cpa_px,
            cpa_ratio,
            t_cpa,
        )
        if zone_risk is not None:
            return zone_risk
        if (
            relative_speed_squared < 1e-6
            or min(speed_first, speed_second) < self.settings.min_object_speed_px_s
        ):
            return "SAFE", cpa_px, cpa_ratio, t_cpa, None

        dot = rx * vx + ry * vy
        if dot >= 0:
            return "SAFE", cpa_px, cpa_ratio, t_cpa, None
        closing_speed = -dot / max(distance, 1.0)
        plausible_intersection = closing_speed >= self.settings.min_object_speed_px_s * 0.25

        if (
            plausible_intersection
            and t_cpa is not None
            and t_cpa <= self.settings.danger_horizon_seconds
            and cpa_ratio <= self.settings.danger_cpa_ratio
        ):
            return "DANGER", cpa_px, cpa_ratio, t_cpa, None
        if (
            plausible_intersection
            and t_cpa is not None
            and t_cpa <= self.settings.caution_horizon_seconds
            and cpa_ratio <= self.settings.caution_cpa_ratio
        ):
            return "CAUTION", cpa_px, cpa_ratio, t_cpa, None
        return "SAFE", cpa_px, cpa_ratio, t_cpa, None

    def _classify_conflict_zone(
        self,
        first: TrackObservation,
        second: TrackObservation,
        frame_width: int,
        frame_height: int,
        cpa_px: float,
        cpa_ratio: float,
        t_cpa: float | None,
    ) -> tuple[str, float, float, float | None, float] | None:
        if (
            not self.settings.conflict_zone
            or min(math.hypot(*first.velocity), math.hypot(*second.velocity))
            < self.settings.min_object_speed_px_s
        ):
            return None
        first_time = self._zone_entry_time(first, frame_width, frame_height)
        second_time = self._zone_entry_time(second, frame_width, frame_height)
        if first_time is None or second_time is None:
            return None
        time_difference = abs(first_time - second_time)
        if time_difference > self.settings.caution_horizon_seconds:
            return None
        level = (
            "DANGER"
            if max(first_time, second_time) <= self.settings.danger_horizon_seconds
            and time_difference <= 0.6
            else "CAUTION"
        )
        return level, cpa_px, cpa_ratio, t_cpa, max(first_time, second_time)

    def _zone_entry_time(
        self, track: TrackObservation, frame_width: int, frame_height: int
    ) -> float | None:
        polygon = self.settings.conflict_zone
        if len(polygon) < 3:
            return None
        horizon = self.settings.caution_horizon_seconds
        steps = max(1, int(horizon * 10))
        for index in range(steps + 1):
            seconds = horizon * index / steps
            point = (
                (track.position[0] + track.velocity[0] * seconds) / frame_width,
                (track.position[1] + track.velocity[1] * seconds) / frame_height,
            )
            if self._point_in_polygon(point, polygon):
                return seconds
        return None

    @staticmethod
    def _point_in_polygon(
        point: tuple[float, float], polygon: tuple[tuple[float, float], ...]
    ) -> bool:
        x, y = point
        inside = False
        previous = polygon[-1]
        for current in polygon:
            x1, y1 = previous
            x2, y2 = current
            if (y1 > y) != (y2 > y):
                crossing_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
                if x < crossing_x:
                    inside = not inside
            previous = current
        return inside

    @staticmethod
    def _relevant(first: str, second: str) -> bool:
        if first not in ROAD_CLASSES or second not in ROAD_CLASSES:
            return False
        return first != second

    @staticmethod
    def _event(
        state: _PairState,
        event_type: str,
        level: str,
        pair: tuple[int, int],
        source: str,
    ) -> RiskEvent:
        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        return RiskEvent(
            event_id=state.event_id,
            timestamp=now,
            event_type=event_type,
            risk_level=level,
            track_ids=pair,
            object_classes=state.classes,
            closest_approach_px=state.cpa_px,
            closest_approach_ratio=state.cpa_ratio,
            time_to_closest_approach_s=(
                state.t_cpa if state.t_cpa is not None and math.isfinite(state.t_cpa) else None
            ),
            zone_entry_time_s=state.zone_entry_time_s,
            source=source,
            description=(
                f"{event_type.title()} of {level.lower()} image-space interaction: "
                f"{state.classes[0]} #{pair[0]} and {state.classes[1]} #{pair[1]}"
            ),
        )
