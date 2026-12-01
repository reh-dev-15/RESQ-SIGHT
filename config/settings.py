"""Centralized configuration and security bounds for ResQ-Sight.

Loads environment variables safely from `.env` (if present) and process
environment without hardcoding secrets. Works with or without `pydantic-settings`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path


def _load_dotenv_file(env_path: Path) -> None:
    """Parse key=value pairs from a local .env file without overriding existing env vars."""
    if not env_path.is_file():
        return
    try:
        content = env_path.read_text(encoding="utf-8")
    except OSError:
        return

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        val = int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc
    if not (minimum <= val <= maximum):
        raise ValueError(f"{name}={val} out of bounds [{minimum}, {maximum}]")
    return val


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        val = float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a float, got {raw!r}") from exc
    if not (minimum <= val <= maximum):
        raise ValueError(f"{name}={val} out of bounds [{minimum}, {maximum}]")
    return val


@dataclass(frozen=True)
class SensorUncertaintyDefaults:
    """Default 1-sigma sensor noise parameters for UAV georeferencing."""

    gnss_horizontal_sigma_m: float = 1.8
    altitude_sigma_m: float = 1.2
    yaw_sigma_deg: float = 0.8
    pitch_sigma_deg: float = 0.6
    roll_sigma_deg: float = 0.6


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    app_name: str = "ResQ-Sight"
    base_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent)
    data_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent / "data")
    outputs_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent / "data" / "outputs")

    # Edge / Jetson mode controls
    edge_mode: bool = False
    frame_stride: int = 5
    edge_frame_stride: int = 15
    inference_imgsz: int = 1280
    edge_inference_imgsz: int = 640

    # Georeferencing accuracy benchmark target (meters)
    target_georef_error_m: float = 10.0
    max_ground_ray_range_m: float = 5000.0
    min_nadir_ray_z_component: float = 0.05

    # Security & API bounds
    max_upload_bytes: int = 50 * 1024 * 1024
    rate_limit_requests_per_min: int = 30
    allowed_origins: tuple[str, ...] = (
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    )

    # Optional LLM configuration (never required; deterministic fallback always active)
    gemini_api_key: str | None = None
    anthropic_api_key: str | None = None

    sensor_defaults: SensorUncertaintyDefaults = field(default_factory=SensorUncertaintyDefaults)

    @property
    def active_frame_stride(self) -> int:
        """Return frame subsampling stride based on edge_mode."""
        return self.edge_frame_stride if self.edge_mode else self.frame_stride

    @property
    def active_imgsz(self) -> int:
        """Return inference resolution based on edge_mode."""
        return self.edge_inference_imgsz if self.edge_mode else self.inference_imgsz

    @property
    def yolo_model_name(self) -> str:
        """Return lightweight nano model in edge mode, small model otherwise."""
        return "yolov8n.pt" if self.edge_mode else "yolov8s.pt"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache validated Settings singleton."""
    base_dir = Path(__file__).resolve().parent.parent
    _load_dotenv_file(base_dir / ".env")

    origins_raw = os.environ.get("ALLOWED_ORIGINS", "")
    origins = (
        tuple(o.strip() for o in origins_raw.split(",") if o.strip())
        if origins_raw.strip()
        else Settings.allowed_origins
    )

    return Settings(
        base_dir=base_dir,
        data_dir=base_dir / "data",
        outputs_dir=base_dir / "data" / "outputs",
        edge_mode=_env_bool("EDGE_MODE", False),
        frame_stride=_env_int("FRAME_STRIDE", 5, 1, 120),
        edge_frame_stride=_env_int("EDGE_FRAME_STRIDE", 15, 1, 120),
        inference_imgsz=_env_int("INFERENCE_IMGSZ", 1280, 320, 4096),
        edge_inference_imgsz=_env_int("EDGE_INFERENCE_IMGSZ", 640, 160, 1280),
        target_georef_error_m=_env_float("TARGET_GEOREF_ERROR_M", 10.0, 0.5, 100.0),
        max_upload_bytes=_env_int("MAX_UPLOAD_MB", 50, 1, 500) * 1024 * 1024,
        rate_limit_requests_per_min=_env_int("RATE_LIMIT_RPM", 30, 1, 600),
        allowed_origins=origins,
        gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
    )
