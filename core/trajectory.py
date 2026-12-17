from __future__ import annotations

import math
import time
from collections import deque

from core.models import Detection, TrackObservation


class TrajectoryTracker:
    """Keep short image-space histories for currently observed ByteTrack IDs."""

    def __init__(self, history_size: int = 20, stale_after_seconds: float = 1.5) -> None:
        self._history_size = history_size
        self._stale_after_seconds = stale_after_seconds
        self._history: dict[int, deque[tuple[float, float, float]]] = {}
        self._last_seen: dict[int, float] = {}

    def update(
        self,
        detections: list[Detection],
        timestamp: float | None = None,
    ) -> list[TrackObservation]:
        now = time.monotonic() if timestamp is None else timestamp
        active: list[TrackObservation] = []

        for detection in detections:
            if detection.track_id is None:
                continue
            x1, _, x2, y2 = detection.bbox
            position = ((x1 + x2) / 2.0, y2)
            history = self._history.setdefault(
                detection.track_id, deque(maxlen=self._history_size)
            )
            history.append((now, position[0], position[1]))
            self._last_seen[detection.track_id] = now
            velocity = self._estimate_velocity(history)
            active.append(
                TrackObservation(
                    track_id=detection.track_id,
                    class_id=detection.class_id,
                    class_name=detection.class_name,
                    confidence=detection.confidence,
                    bbox=detection.bbox,
                    position=position,
                    velocity=velocity,
                    timestamp=now,
                    history=tuple(history),
                )
            )

        stale = [
            track_id
            for track_id, last_seen in self._last_seen.items()
            if now - last_seen > self._stale_after_seconds
        ]
        for track_id in stale:
            self._last_seen.pop(track_id, None)
            self._history.pop(track_id, None)
        return active

    @staticmethod
    def _estimate_velocity(
        history: deque[tuple[float, float, float]],
    ) -> tuple[float, float]:
        if len(history) < 2:
            return (0.0, 0.0)
        first = history[0]
        last = history[-1]
        elapsed = last[0] - first[0]
        if elapsed <= 1e-6:
            return (0.0, 0.0)
        vx = (last[1] - first[1]) / elapsed
        vy = (last[2] - first[2]) / elapsed
        if not math.isfinite(vx) or not math.isfinite(vy):
            return (0.0, 0.0)
        return (vx, vy)

    def reset(self) -> None:
        self._history.clear()
        self._last_seen.clear()
