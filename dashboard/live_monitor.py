from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime

import cv2
from PySide6 import QtCore

from config import AppSettings, OUTPUT_DIR
from core.detector import RoadUserDetector
from core.risk_engine import RiskEngine
from core.trajectory import TrajectoryTracker
from core.video_source import VideoInput, VideoSource
from reporting.event_logger import EventLogger


class AnalysisWorker(QtCore.QThread):
    status_changed = QtCore.Signal(str)
    event_created = QtCore.Signal(object)
    error_occurred = QtCore.Signal(str)
    session_finished = QtCore.Signal(object)

    def __init__(
        self,
        source: VideoInput,
        source_label: str,
        settings: AppSettings,
    ) -> None:
        super().__init__()
        self.source = source
        self.source_label = source_label
        self.settings = settings
        self.session_id = (
            datetime.now().strftime("%Y%m%d_%H%M%S")
            + "_"
            + uuid.uuid4().hex[:6]
        )
        self.session_dir = OUTPUT_DIR / "events" / self.session_id
        self.video_dir = OUTPUT_DIR / "videos" / self.session_id
        self.summary_path = self.session_dir / "session_summary.json"
        self.events_path = self.session_dir / "events.csv"
        self.tracks_path = self.session_dir / "tracking.csv"
        self._stop = threading.Event()
        self._recording_lock = threading.Lock()
        self._recording_enabled = False
        self._snapshot_lock = threading.Lock()
        self._latest_frame = None
        self._latest_metrics: dict[str, object] = {
            "status": "Starting",
            "risk": "SAFE",
            "pedestrians": 0,
            "motorcycles": 0,
            "vehicles": 0,
            "track_ids": [],
            "fps": 0.0,
            "source": source_label,
        }

    def request_stop(self) -> None:
        self._stop.set()

    def set_recording(self, enabled: bool) -> None:
        with self._recording_lock:
            self._recording_enabled = enabled

    def snapshot(self):
        with self._snapshot_lock:
            frame = None if self._latest_frame is None else self._latest_frame.copy()
            return frame, dict(self._latest_metrics)

    def run(self) -> None:
        session_started = datetime.now().astimezone().isoformat(timespec="seconds")
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.video_dir.mkdir(parents=True, exist_ok=True)
        logger = EventLogger(self.events_path, self.tracks_path)
        video_source = VideoSource(self.source)
        writer = None
        recording_paths: list[str] = []
        frame_count = 0
        fps = 0.0
        last_frame_time = 0.0
        last_source_status = ""
        tracker = TrajectoryTracker()
        risk_engine = RiskEngine(self.settings.risk)
        try:
            self.status_changed.emit("Loading YOLOv8n on CPU")
            detector = RoadUserDetector(
                self.settings.model_path,
                self.settings.confidence,
                self.settings.image_size,
                self.settings.device,
            )
            video_source.start()
            self.status_changed.emit("Connecting to video source")
            while not self._stop.is_set():
                source_status = video_source.status
                if source_status != last_source_status:
                    last_source_status = source_status
                    self.status_changed.emit(source_status)
                item = video_source.read_latest()
                if item is None:
                    if video_source.ended:
                        break
                    self._stop.wait(0.01)
                    continue
                frame, capture_timestamp = item
                now = time.monotonic()
                elapsed = now - last_frame_time if last_frame_time else 0.0
                last_frame_time = now
                if elapsed > 0:
                    instant_fps = 1.0 / elapsed
                    fps = instant_fps if fps == 0 else fps * 0.85 + instant_fps * 0.15

                detections, annotated = detector.detect_and_track(frame)
                tracks = tracker.update(detections, capture_timestamp)
                height, width = frame.shape[:2]
                assessment = risk_engine.update(
                    tracks, width, height, self.source_label
                )
                timestamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
                logger.log_tracks(tracks, timestamp, self.source_label)
                for event in assessment.events:
                    logger.log_event(event)
                    self.event_created.emit(event)

                counts = {
                    "pedestrians": sum(track.class_name == "person" for track in tracks),
                    "motorcycles": sum(track.class_name == "motorcycle" for track in tracks),
                    "vehicles": sum(
                        track.class_name in {"car", "bus", "truck", "bicycle"}
                        for track in tracks
                    ),
                }
                self._draw_status(annotated, assessment.state, fps, counts)

                with self._recording_lock:
                    recording_enabled = self._recording_enabled
                if recording_enabled and writer is None:
                    path = self.video_dir / f"annotated_{len(recording_paths) + 1:02d}.mp4"
                    candidate = cv2.VideoWriter(
                        str(path),
                        cv2.VideoWriter_fourcc(*"mp4v"),
                        max(1.0, min(30.0, fps or 15.0)),
                        (width, height),
                    )
                    if not candidate.isOpened():
                        candidate.release()
                        self.error_occurred.emit(
                            f"Could not create annotated recording: {path}"
                        )
                        self.set_recording(False)
                    else:
                        writer = candidate
                        recording_paths.append(str(path))
                if writer is not None:
                    if recording_enabled:
                        writer.write(annotated)
                    else:
                        writer.release()
                        writer = None

                frame_count += 1
                metrics: dict[str, object] = {
                    "status": video_source.status,
                    "risk": assessment.state,
                    **counts,
                    "track_ids": [track.track_id for track in tracks],
                    "fps": fps,
                    "source": self.source_label,
                    "active_interactions": assessment.active_interactions,
                    "closest_approach_ratio": assessment.closest_approach_ratio,
                    "time_to_closest_approach_s": assessment.time_to_closest_approach_s,
                }
                with self._snapshot_lock:
                    self._latest_frame = annotated
                    self._latest_metrics = metrics
            self.status_changed.emit(video_source.status)
        except Exception as exc:
            self.error_occurred.emit(f"Analysis failed: {exc}")
            self.status_changed.emit("Analysis error")
        finally:
            if writer is not None:
                writer.release()
            video_source.close()
            summary = {
                "session_id": self.session_id,
                "started_at": session_started,
                "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "source": self.source_label,
                "frames_processed": frame_count,
                "last_fps": round(fps, 2),
                "events_csv": str(self.events_path),
                "tracking_csv": str(self.tracks_path),
                "annotated_videos": recording_paths,
                "summary_path": str(self.summary_path),
                "note": (
                    "Image-space experimental risk estimates only; no calibrated "
                    "distance, TTC, PET, or collision probability."
                ),
            }
            try:
                logger.save_summary(self.summary_path, summary)
            except OSError as exc:
                self.error_occurred.emit(f"Could not save session summary: {exc}")
            self.session_finished.emit(summary)

    @staticmethod
    def _draw_status(frame, risk: str, fps: float, counts: dict[str, int]) -> None:
        colors = {
            "SAFE": (73, 193, 124),
            "CAUTION": (32, 190, 239),
            "DANGER": (70, 76, 234),
        }
        color = colors.get(risk, (230, 230, 230))
        cv2.rectangle(frame, (12, 12), (350, 112), (26, 31, 39), -1)
        cv2.putText(
            frame, f"RISK: {risk}", (24, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.85, color, 2
        )
        cv2.putText(
            frame,
            f"FPS {fps:.1f}  P {counts['pedestrians']}  M {counts['motorcycles']}",
            (24, 82),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (235, 239, 244),
            1,
        )
