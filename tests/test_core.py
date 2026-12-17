from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

import cv2
import numpy as np

from config import RiskSettings
from core.models import Detection, TrackObservation
from core.risk_engine import RiskEngine
from core.trajectory import TrajectoryTracker
from core.video_source import VideoSource, display_video_source, parse_video_source


def track(
    track_id: int,
    class_name: str,
    position: tuple[float, float],
    velocity: tuple[float, float],
) -> TrackObservation:
    x, y = position
    return TrackObservation(
        track_id=track_id,
        class_id=0 if class_name == "person" else 3,
        class_name=class_name,
        confidence=0.9,
        bbox=(x - 5, y - 10, x + 5, y),
        position=position,
        velocity=velocity,
        timestamp=1.0,
        history=((0.5, x - velocity[0] * 0.5, y - velocity[1] * 0.5), (1.0, x, y)),
    )


class VideoSourceTests(unittest.TestCase):
    def test_parse_source_validates_file_and_streams(self) -> None:
        self.assertEqual(parse_video_source("Camera 2"), 2)
        self.assertEqual(parse_video_source("rtsp://127.0.0.1/test"), "rtsp://127.0.0.1/test")
        self.assertEqual(
            display_video_source("rtsp://user:password@camera.local/stream"),
            "rtsp://[redacted]@camera.local/stream",
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.mp4"
            path.touch()
            self.assertEqual(parse_video_source(str(path)), str(path.resolve()))
            with self.assertRaises(ValueError):
                parse_video_source(str(path.with_suffix(".txt")))

    def test_file_source_delivers_latest_frame_and_finishes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.avi"
            writer = cv2.VideoWriter(
                str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (64, 48)
            )
            if not writer.isOpened():
                self.skipTest("OpenCV has no MJPG video writer available")
            for value in range(5):
                writer.write(np.full((48, 64, 3), value * 30, dtype=np.uint8))
            writer.release()

            source = VideoSource(str(path))
            source.start()
            deadline = time.monotonic() + 5.0
            frames = 0
            last_frame = None
            while time.monotonic() < deadline:
                item = source.read_latest()
                if item is not None:
                    frames += 1
                    last_frame = item[0]
                elif source.ended:
                    break
                time.sleep(0.02)
            source.close()
            self.assertTrue(source.ended)
            self.assertEqual(frames, 5)
            self.assertIsNotNone(last_frame)
            self.assertEqual(last_frame.shape[:2], (48, 64))


class TrackingAndRiskTests(unittest.TestCase):
    def test_trajectory_velocity_uses_ground_contact_position(self) -> None:
        tracker = TrajectoryTracker()
        first = Detection(0, "person", 0.9, (10, 10, 30, 50), 7)
        second = Detection(0, "person", 0.9, (20, 10, 40, 50), 7)
        tracker.update([first], timestamp=1.0)
        observation = tracker.update([second], timestamp=2.0)[0]
        self.assertEqual(observation.position, (30.0, 50.0))
        self.assertEqual(observation.velocity, (10.0, 0.0))

    def test_crossing_pair_stabilizes_escalates_and_releases(self) -> None:
        engine = RiskEngine(
            RiskSettings(
                caution_frames=2,
                danger_frames=3,
                release_frames=2,
                missing_track_grace_frames=2,
            )
        )
        pair = [
            track(1, "person", (100, 100), (50, 0)),
            track(2, "motorcycle", (200, 100), (-50, 0)),
        ]
        states = [
            engine.update(pair, 1000, 1000, "test").state
            for _ in range(3)
        ]
        self.assertEqual(states, ["SAFE", "CAUTION", "DANGER"])
        self.assertEqual(engine.update([], 1000, 1000, "test").state, "DANGER")
        self.assertEqual(engine.update([], 1000, 1000, "test").state, "SAFE")

    def test_close_but_nonclosing_pair_does_not_raise_risk(self) -> None:
        engine = RiskEngine(RiskSettings(caution_frames=1, danger_frames=1))
        tracks = [
            track(1, "person", (100, 100), (-30, 0)),
            track(2, "motorcycle", (130, 100), (30, 0)),
        ]
        assessment = engine.update(tracks, 1000, 1000, "test")
        self.assertEqual(assessment.state, "SAFE")
        self.assertEqual(assessment.active_interactions, 0)

    def test_configured_conflict_zone_detects_shared_approach(self) -> None:
        engine = RiskEngine(
            RiskSettings(
                caution_frames=1,
                danger_frames=1,
                conflict_zone=((0.4, 0.4), (0.6, 0.4), (0.6, 0.6), (0.4, 0.6)),
            )
        )
        tracks = [
            track(1, "person", (300, 500), (40, 0)),
            track(2, "motorcycle", (300, 500), (40, 0)),
        ]
        assessment = engine.update(tracks, 1000, 1000, "test")
        self.assertEqual(assessment.state, "CAUTION")
        self.assertEqual(assessment.active_interactions, 1)
        self.assertIsNone(assessment.events[0].time_to_closest_approach_s)
        self.assertGreater(assessment.events[0].zone_entry_time_s, 0)

    def test_reopened_interaction_gets_a_new_event_id(self) -> None:
        engine = RiskEngine(
            RiskSettings(caution_frames=1, danger_frames=1, release_frames=1)
        )
        crossing = [
            track(1, "person", (100, 100), (50, 0)),
            track(2, "motorcycle", (200, 100), (-50, 0)),
        ]
        first = engine.update(crossing, 1000, 1000, "test").events[0]
        separated = [
            track(1, "person", (100, 100), (0, 0)),
            track(2, "motorcycle", (500, 500), (0, 0)),
        ]
        ended = engine.update(separated, 1000, 1000, "test").events[0]
        self.assertEqual(ended.event_type, "end")
        next_event = engine.update(crossing, 1000, 1000, "test").events[0]
        self.assertNotEqual(first.event_id, next_event.event_id)


if __name__ == "__main__":
    unittest.main()
