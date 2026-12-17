from __future__ import annotations

from pathlib import Path

import cv2
from ultralytics import YOLO

from core.models import Detection


ROAD_USER_CLASSES = (0, 1, 2, 3, 5, 7)
CLASS_NAMES = {
    0: "person",
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}


class RoadUserDetector:
    def __init__(
        self,
        model_path: Path,
        confidence: float = 0.25,
        image_size: int = 512,
        device: str = "cpu",
    ) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(
                f"YOLO model not found at {model_path}. Place yolov8n.pt in the "
                "project folder before starting analysis."
            )
        self.model = YOLO(str(model_path))
        self.confidence = confidence
        self.image_size = image_size
        self.device = device

    def detect_and_track(self, frame) -> tuple[list[Detection], object]:
        results = self.model.track(
            source=frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=list(ROAD_USER_CLASSES),
            conf=self.confidence,
            imgsz=self.image_size,
            device=self.device,
            verbose=False,
        )
        result = results[0]
        detections: list[Detection] = []
        boxes = result.boxes
        if boxes is not None:
            coordinates = boxes.xyxy.cpu().tolist()
            class_ids = boxes.cls.cpu().tolist()
            confidences = boxes.conf.cpu().tolist()
            ids = boxes.id.int().cpu().tolist() if boxes.id is not None else [None] * len(coordinates)
            for bbox, class_id, confidence, track_id in zip(
                coordinates, class_ids, confidences, ids
            ):
                integer_class = int(class_id)
                detections.append(
                    Detection(
                        class_id=integer_class,
                        class_name=CLASS_NAMES.get(integer_class, f"class-{integer_class}"),
                        confidence=float(confidence),
                        bbox=tuple(float(value) for value in bbox),
                        track_id=None if track_id is None else int(track_id),
                    )
                )
        annotated = result.plot()
        return detections, annotated

    @staticmethod
    def camera_indices(max_index: int = 6) -> list[int]:
        cameras: list[int] = []
        for index in range(max_index):
            capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            if capture.isOpened():
                cameras.append(index)
            capture.release()
        return cameras
