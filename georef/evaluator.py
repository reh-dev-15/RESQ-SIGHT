"""Georeferencing accuracy benchmark against synthetic/known Ground Control Points (GCPs).

Computes per-point positional error in meters, aggregate summary metrics
(mean, RMSE, median, CE90, max, 95% uncertainty containment rate), checks
compliance against the 10 m target, and exports a clean CSV report.
"""

from __future__ import annotations

import csv
import json
import math
import random
import statistics
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from georef.camera_model import CameraIntrinsics, GeorefValidationError, UAVPose
from georef.raycaster import enu_offset_to_wgs84, haversine_distance_m
from georef.uncertainty import SensorNoiseModel, georeference_with_uncertainty


@dataclass(frozen=True)
class GroundControlObservation:
    """A single UAV pixel observation paired with a surveyed ground-truth coordinate."""

    gcp_id: str
    label: str
    pixel_u: float
    pixel_v: float
    pose: UAVPose
    true_latitude: float
    true_longitude: float


@dataclass(frozen=True)
class GCPEvaluationRecord:
    """Per-GCP evaluation row comparing predicted vs. ground-truth position."""

    gcp_id: str
    label: str
    pitch_deg: float
    altitude_agl_m: float
    pred_latitude: float
    pred_longitude: float
    true_latitude: float
    true_longitude: float
    error_m: float
    confidence_radius_95_m: float
    within_95_circle: bool
    within_target_10m: bool
    uncertainty_tier: str


@dataclass(frozen=True)
class NoiseStressReport:
    """Monte Carlo benchmark under realistic UAV GNSS, altitude, and IMU attitude noise."""

    trials: int
    total_observations: int
    gnss_sigma_m: float
    altitude_sigma_m: float
    attitude_sigma_deg: float
    mean_error_m: float
    rmse_m: float
    ce90_m: float
    max_error_m: float
    containment_95_pct: float
    meets_target_10m: bool


@dataclass(frozen=True)
class AccuracyReport:
    """Flight-level georeferencing accuracy report benchmarked against target_error_m."""

    total_points: int
    target_error_m: float
    mean_error_m: float
    rmse_m: float
    median_error_m: float
    ce90_m: float
    max_error_m: float
    containment_95_pct: float
    meets_target: bool
    records: tuple[GCPEvaluationRecord, ...]
    noise_stress: NoiseStressReport | None = None

    def to_chart_payload(self) -> dict[str, Any]:
        """Serialize report into a JSON-ready structure for UI charts and API responses."""
        payload: dict[str, Any] = {
            "summary": {
                "total_points": self.total_points,
                "target_error_m": round(self.target_error_m, 2),
                "mean_error_m": round(self.mean_error_m, 3),
                "rmse_m": round(self.rmse_m, 3),
                "median_error_m": round(self.median_error_m, 3),
                "ce90_m": round(self.ce90_m, 3),
                "max_error_m": round(self.max_error_m, 3),
                "containment_95_pct": round(self.containment_95_pct, 1),
                "meets_target": self.meets_target,
                "is_simulated_flight": True,
            },
            "points": [asdict(r) for r in self.records],
        }
        if self.noise_stress is not None:
            payload["noise_stress"] = asdict(self.noise_stress)
        return payload


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lo = int(math.floor(rank))
    hi = min(len(sorted_values) - 1, lo + 1)
    frac = rank - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


class GeorefEvaluator:
    """Evaluates georeferencing pipeline precision against Ground Control Points."""

    def __init__(
        self,
        target_error_m: float = 10.0,
        noise_model: SensorNoiseModel | None = None,
    ) -> None:
        if target_error_m <= 0.0:
            raise GeorefValidationError("target_error_m must be positive")
        self.target_error_m = float(target_error_m)
        self.noise_model = noise_model or SensorNoiseModel()

    @staticmethod
    def load_observations_from_json(
        json_path: Path,
    ) -> tuple[CameraIntrinsics, list[GroundControlObservation]]:
        """Load camera intrinsics and GCP observations from a validated JSON file."""
        resolved = json_path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Ground truth dataset not found: {resolved}")

        payload = json.loads(resolved.read_text(encoding="utf-8"))
        cam_raw = payload["camera_intrinsics"]
        intrinsics = CameraIntrinsics(
            image_width_px=int(cam_raw["image_width_px"]),
            image_height_px=int(cam_raw["image_height_px"]),
            focal_length_mm=float(cam_raw["focal_length_mm"]),
            sensor_width_mm=float(cam_raw["sensor_width_mm"]),
            sensor_height_mm=float(cam_raw["sensor_height_mm"]),
        )

        observations: list[GroundControlObservation] = []
        for item in payload["observations"]:
            pose_raw = item["uav_pose"]
            pose = UAVPose(
                latitude=float(pose_raw["latitude"]),
                longitude=float(pose_raw["longitude"]),
                altitude_agl_m=float(pose_raw["altitude_agl_m"]),
                yaw_deg=float(pose_raw["yaw_deg"]),
                pitch_deg=float(pose_raw["pitch_deg"]),
                roll_deg=float(pose_raw["roll_deg"]),
            )
            observations.append(
                GroundControlObservation(
                    gcp_id=str(item["gcp_id"]),
                    label=str(item["label"]),
                    pixel_u=float(item["pixel_u"]),
                    pixel_v=float(item["pixel_v"]),
                    pose=pose,
                    true_latitude=float(item["true_latitude"]),
                    true_longitude=float(item["true_longitude"]),
                )
            )
        return intrinsics, observations

    def evaluate(
        self,
        intrinsics: CameraIntrinsics,
        observations: list[GroundControlObservation],
    ) -> AccuracyReport:
        """Compute accuracy metrics over all Ground Control Point observations."""
        if not observations:
            raise GeorefValidationError("At least one GCP observation is required for evaluation")

        records: list[GCPEvaluationRecord] = []
        errors: list[float] = []

        for obs in observations:
            if not (-90.0 <= obs.true_latitude <= 90.0) or not (-180.0 <= obs.true_longitude <= 180.0):
                raise GeorefValidationError(f"Invalid ground-truth coordinate on {obs.gcp_id}")

            result = georeference_with_uncertainty(
                obs.pixel_u,
                obs.pixel_v,
                obs.pose,
                intrinsics,
                noise_model=self.noise_model,
            )
            err_m = haversine_distance_m(
                result.georef.latitude,
                result.georef.longitude,
                obs.true_latitude,
                obs.true_longitude,
            )
            errors.append(err_m)
            r95 = result.uncertainty.confidence_radius_95_m

            records.append(
                GCPEvaluationRecord(
                    gcp_id=obs.gcp_id,
                    label=obs.label,
                    pitch_deg=obs.pose.pitch_deg,
                    altitude_agl_m=obs.pose.altitude_agl_m,
                    pred_latitude=round(result.georef.latitude, 7),
                    pred_longitude=round(result.georef.longitude, 7),
                    true_latitude=round(obs.true_latitude, 7),
                    true_longitude=round(obs.true_longitude, 7),
                    error_m=round(err_m, 3),
                    confidence_radius_95_m=round(r95, 3),
                    within_95_circle=err_m <= r95,
                    within_target_10m=err_m <= self.target_error_m,
                    uncertainty_tier=result.uncertainty.uncertainty_tier,
                )
            )

        sorted_errs = sorted(errors)
        mean_err = statistics.fmean(errors)
        rmse = math.sqrt(sum(e * e for e in errors) / len(errors))
        median_err = statistics.median(sorted_errs)
        ce90 = _percentile(sorted_errs, 90.0)
        max_err = max(errors)
        containment = (sum(1 for r in records if r.within_95_circle) / len(records)) * 100.0

        stress = self.run_noise_stress_test(intrinsics, observations)

        return AccuracyReport(
            total_points=len(records),
            target_error_m=self.target_error_m,
            mean_error_m=mean_err,
            rmse_m=rmse,
            median_error_m=median_err,
            ce90_m=ce90,
            max_error_m=max_err,
            containment_95_pct=containment,
            meets_target=mean_err <= self.target_error_m,
            records=tuple(records),
            noise_stress=stress,
        )

    def run_noise_stress_test(
        self,
        intrinsics: CameraIntrinsics,
        observations: list[GroundControlObservation],
        trials: int = 40,
        gnss_sigma_m: float = 3.2,
        altitude_sigma_m: float = 1.8,
        attitude_sigma_deg: float = 1.4,
        seed: int = 42,
    ) -> NoiseStressReport:
        """Stress-test georeferencing under realistic UAV GNSS (2-5m) & IMU (1-2 deg) noise."""
        rng = random.Random(seed)
        stress_noise = SensorNoiseModel(
            gnss_horizontal_sigma_m=gnss_sigma_m,
            altitude_sigma_m=altitude_sigma_m,
            yaw_sigma_deg=attitude_sigma_deg,
            pitch_sigma_deg=attitude_sigma_deg,
            roll_sigma_deg=attitude_sigma_deg,
        )
        errors: list[float] = []
        inside_95 = 0

        for _ in range(trials):
            for obs in observations:
                d_east = rng.gauss(0.0, gnss_sigma_m)
                d_north = rng.gauss(0.0, gnss_sigma_m)
                p_lat, p_lon = enu_offset_to_wgs84(obs.pose.latitude, obs.pose.longitude, d_east, d_north)
                noisy_pose = UAVPose(
                    latitude=p_lat,
                    longitude=p_lon,
                    altitude_agl_m=max(20.0, obs.pose.altitude_agl_m + rng.gauss(0.0, altitude_sigma_m)),
                    yaw_deg=obs.pose.yaw_deg + rng.gauss(0.0, attitude_sigma_deg),
                    pitch_deg=max(-90.0, min(-15.0, obs.pose.pitch_deg + rng.gauss(0.0, attitude_sigma_deg))),
                    roll_deg=max(-45.0, min(45.0, obs.pose.roll_deg + rng.gauss(0.0, attitude_sigma_deg))),
                )
                res = georeference_with_uncertainty(
                    obs.pixel_u,
                    obs.pixel_v,
                    noisy_pose,
                    intrinsics,
                    noise_model=stress_noise,
                )
                err_m = haversine_distance_m(
                    res.georef.latitude,
                    res.georef.longitude,
                    obs.true_latitude,
                    obs.true_longitude,
                )
                errors.append(err_m)
                if err_m <= res.uncertainty.confidence_radius_95_m:
                    inside_95 += 1

        sorted_errs = sorted(errors)
        mean_err = statistics.fmean(errors)
        rmse = math.sqrt(sum(e * e for e in errors) / len(errors))
        ce90 = _percentile(sorted_errs, 90.0)
        cov_pct = (inside_95 / len(errors)) * 100.0

        return NoiseStressReport(
            trials=trials,
            total_observations=len(errors),
            gnss_sigma_m=gnss_sigma_m,
            altitude_sigma_m=altitude_sigma_m,
            attitude_sigma_deg=attitude_sigma_deg,
            mean_error_m=round(mean_err, 3),
            rmse_m=round(rmse, 3),
            ce90_m=round(ce90, 3),
            max_error_m=round(max(errors), 3),
            containment_95_pct=round(cov_pct, 1),
            meets_target_10m=mean_err <= self.target_error_m,
        )

    @staticmethod
    def export_csv_report(report: AccuracyReport, output_dir: Path, filename: str = "georef_accuracy_report.csv") -> Path:
        """Write accuracy evaluation records to CSV safely inside output_dir."""
        safe_name = Path(filename).name
        if not safe_name.endswith(".csv") or safe_name in {"", ".", ".."}:
            raise GeorefValidationError(f"Unsafe CSV filename: {filename!r}")

        output_dir.mkdir(parents=True, exist_ok=True)
        out_path = (output_dir / safe_name).resolve()
        if out_path.parent != output_dir.resolve():
            raise GeorefValidationError("Path traversal detected in CSV export target")

        fieldnames = [
            "gcp_id",
            "label",
            "pitch_deg",
            "altitude_agl_m",
            "pred_latitude",
            "pred_longitude",
            "true_latitude",
            "true_longitude",
            "error_m",
            "confidence_radius_95_m",
            "within_95_circle",
            "within_target_10m",
            "uncertainty_tier",
        ]
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for rec in report.records:
                writer.writerow(asdict(rec))
        return out_path
