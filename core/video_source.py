from __future__ import annotations

import queue
import threading
import time
from pathlib import Path
from typing import TypeAlias
from urllib.parse import urlsplit, urlunsplit

import cv2
import numpy as np


VideoInput: TypeAlias = int | str


def parse_video_source(value: str) -> VideoInput:
    source = value.strip()
    if not source:
        raise ValueError("Enter a camera index, video file, or supported stream URL.")
    if source.lower().startswith("camera "):
        source = source[7:].strip()
    if source.isdigit():
        return int(source)
    if source.lower().startswith(("rtsp://", "rtsps://", "http://", "https://")):
        return source
    path = Path(source).expanduser()
    if path.suffix.lower() not in {
        ".mp4", ".avi", ".mov", ".mkv", ".m4v", ".wmv", ".webm", ".mpeg", ".mpg"
    }:
        raise ValueError(f"Unsupported video extension: {path.suffix or '(none)'}")
    if not path.is_file():
        raise FileNotFoundError(f"Video file does not exist: {path}")
    return str(path.resolve())


def display_video_source(source: VideoInput) -> str:
    if isinstance(source, int):
        return f"Camera {source}"
    if not source.lower().startswith(("rtsp://", "rtsps://", "http://", "https://")):
        return source
    try:
        parts = urlsplit(source)
        if parts.username is None and parts.password is None:
            return source
        hostname = parts.hostname or ""
        if ":" in hostname and not hostname.startswith("["):
            hostname = f"[{hostname}]"
        if parts.port is not None:
            hostname = f"{hostname}:{parts.port}"
        return urlunsplit(parts._replace(netloc=f"[redacted]@{hostname}"))
    except ValueError:
        return "Stream URL"


class VideoSource:
    """OpenCV reader with a single-slot frame buffer and live-stream retries."""

    def __init__(self, source: VideoInput, reconnect_delay: float = 1.0) -> None:
        self.source = source
        self.reconnect_delay = reconnect_delay
        self._frames: queue.Queue[tuple[np.ndarray, float]] = queue.Queue(maxsize=1)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._capture: cv2.VideoCapture | None = None
        self._status = "Waiting to connect"
        self._ended = False
        self._is_live = isinstance(source, int) or (
            isinstance(source, str)
            and source.lower().startswith(("rtsp://", "rtsps://", "http://", "https://"))
        )

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    @property
    def ended(self) -> bool:
        return self._ended

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("Video source has already been started")
        self._thread = threading.Thread(target=self._read_loop, name="crossguard-video", daemon=True)
        self._thread.start()

    def read_latest(self) -> tuple[np.ndarray, float] | None:
        if not self._is_live:
            try:
                return self._frames.get_nowait()
            except queue.Empty:
                return None
        latest = None
        while True:
            try:
                latest = self._frames.get_nowait()
            except queue.Empty:
                return latest

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        with self._lock:
            self._status = "Stopped"

    def _set_status(self, status: str) -> None:
        with self._lock:
            self._status = status

    def _open(self) -> cv2.VideoCapture:
        if isinstance(self.source, int):
            capture = cv2.VideoCapture(self.source, cv2.CAP_DSHOW)
        elif self._is_live:
            try:
                capture = cv2.VideoCapture(
                    self.source,
                    cv2.CAP_FFMPEG,
                    [
                        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                        5000,
                        cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                        3000,
                    ],
                )
            except cv2.error:
                capture = cv2.VideoCapture(self.source)
        else:
            capture = cv2.VideoCapture(self.source)
        if not capture.isOpened():
            capture.release()
            raise OSError(f"OpenCV could not open source {self.source!r}")
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return capture

    def _read_loop(self) -> None:
        while not self._stop.is_set():
            try:
                capture = self._open()
                with self._lock:
                    self._capture = capture
                self._set_status("Connected")
                source_fps = capture.get(cv2.CAP_PROP_FPS)
                frame_index = 0
                media_start = time.monotonic()
                while not self._stop.is_set():
                    ok, frame = capture.read()
                    if not ok or frame is None:
                        if not self._is_live:
                            self._ended = True
                            self._set_status("End of video")
                            capture.release()
                            with self._lock:
                                self._capture = None
                            return
                        self._set_status("Stream interrupted; reconnecting")
                        break
                    if not self._is_live and source_fps > 0:
                        timestamp = frame_index / source_fps
                    else:
                        timestamp = time.monotonic() - media_start
                    item = (frame, timestamp)
                    frame_index += 1
                    if self._is_live:
                        try:
                            self._frames.put_nowait(item)
                        except queue.Full:
                            try:
                                self._frames.get_nowait()
                            except queue.Empty:
                                pass
                            self._frames.put_nowait(item)
                    else:
                        while not self._stop.is_set():
                            try:
                                self._frames.put(item, timeout=0.05)
                                break
                            except queue.Full:
                                continue
                capture.release()
                with self._lock:
                    self._capture = None
            except (OSError, cv2.error) as exc:
                if not self._is_live:
                    self._set_status(f"Source error: {exc}")
                    self._ended = True
                    return
                self._set_status(f"Connection failed; retrying: {exc}")
            if self._is_live and not self._stop.wait(self.reconnect_delay):
                continue
            break
        self._set_status("Stopped")
