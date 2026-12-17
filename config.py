from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parent
MODEL_PATH = ROOT_DIR / "yolov8n.pt"
OUTPUT_DIR = ROOT_DIR / "outputs"
SETTINGS_PATH = ROOT_DIR / "settings.json"


@dataclass(frozen=True)
class RiskSettings:
    caution_cpa_ratio: float = 0.075
    danger_cpa_ratio: float = 0.035
    caution_horizon_seconds: float = 3.0
    danger_horizon_seconds: float = 1.25
    min_object_speed_px_s: float = 10.0
    caution_frames: int = 2
    danger_frames: int = 3
    release_frames: int = 8
    missing_track_grace_frames: int = 5
    conflict_zone: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True)
class AppSettings:
    model_path: Path = MODEL_PATH
    confidence: float = 0.25
    image_size: int = 512
    device: str = "cpu"
    risk: RiskSettings = RiskSettings()


def load_settings(path: Path = SETTINGS_PATH) -> AppSettings:
    if not path.is_file():
        return AppSettings()

    try:
        values: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read settings file {path}: {exc}") from exc
    if not isinstance(values, dict):
        raise ValueError("Settings file must contain a JSON object")

    risk_values = values.pop("risk", {})
    if not isinstance(risk_values, dict):
        raise ValueError("risk settings must be a JSON object")
    allowed_app = {"confidence", "image_size", "device"}
    allowed_risk = set(asdict(RiskSettings()))
    unknown_app = set(values) - allowed_app
    unknown_risk = set(risk_values) - allowed_risk
    if unknown_app or unknown_risk:
        raise ValueError(
            "Unknown settings: "
            f"application={sorted(unknown_app)}, risk={sorted(unknown_risk)}"
        )
    if "conflict_zone" in risk_values:
        try:
            zone = risk_values["conflict_zone"]
            if not isinstance(zone, list) or any(
                not isinstance(point, list) or len(point) != 2 for point in zone
            ):
                raise ValueError
            risk_values["conflict_zone"] = tuple(
                (float(point[0]), float(point[1])) for point in zone
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("conflict_zone must be a list of normalized [x, y] points") from exc

    defaults = AppSettings()
    app_values = {
        "model_path": MODEL_PATH,
        "confidence": values.get("confidence", defaults.confidence),
        "image_size": values.get("image_size", defaults.image_size),
        "device": values.get("device", defaults.device),
        "risk": RiskSettings(**risk_values),
    }
    settings = AppSettings(**app_values)
    _validate_settings(settings)
    return settings


def save_settings(settings: AppSettings, path: Path = SETTINGS_PATH) -> None:
    _validate_settings(settings)
    values = asdict(settings)
    values.pop("model_path", None)
    values.pop("device", None)
    path.write_text(json.dumps(values, indent=2), encoding="utf-8")


def _validate_settings(settings: AppSettings) -> None:
    numeric_values = (
        settings.confidence,
        settings.risk.caution_cpa_ratio,
        settings.risk.danger_cpa_ratio,
        settings.risk.caution_horizon_seconds,
        settings.risk.danger_horizon_seconds,
        settings.risk.min_object_speed_px_s,
    )
    if any(not math.isfinite(value) for value in numeric_values):
        raise ValueError("Numeric settings must be finite values")
    if not 0.05 <= settings.confidence <= 0.95:
        raise ValueError("confidence must be between 0.05 and 0.95")
    if settings.image_size < 160 or settings.image_size > 1280:
        raise ValueError("image_size must be between 160 and 1280")
    if not (
        0.0 < settings.risk.danger_cpa_ratio
        <= settings.risk.caution_cpa_ratio
        <= 1.0
    ):
        raise ValueError(
            "CPA ratios must satisfy 0 < danger_cpa_ratio <= caution_cpa_ratio <= 1"
        )
    if (
        settings.risk.caution_horizon_seconds <= 0
        or settings.risk.danger_horizon_seconds <= 0
        or settings.risk.min_object_speed_px_s < 0
        or settings.risk.caution_frames < 1
        or settings.risk.danger_frames < 1
        or settings.risk.release_frames < 1
        or settings.risk.missing_track_grace_frames < 1
    ):
        raise ValueError("Risk horizons, frame counts, and speeds must be positive")
    _validate_conflict_zone(settings.risk.conflict_zone)


def _validate_conflict_zone(points: tuple[tuple[float, float], ...]) -> None:
    if points and len(points) < 3:
        raise ValueError("conflict_zone needs at least three normalized points")
    if any(not 0.0 <= coordinate <= 1.0 for point in points for coordinate in point):
        raise ValueError("conflict_zone coordinates must be between 0 and 1")
