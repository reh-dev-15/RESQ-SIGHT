"""Georeferencing verification and accuracy report endpoints/handlers."""

from __future__ import annotations

from typing import Any

from config.settings import get_settings
from georef.camera_model import CameraIntrinsics, UAVPose
from georef.evaluator import GeorefEvaluator
from georef.uncertainty import SensorNoiseModel, georeference_with_uncertainty


def get_georef_accuracy_report() -> dict[str, Any]:
    """Run GCP accuracy benchmark against the 10 m target and export CSV."""
    settings = get_settings()
    gcp_path = settings.data_dir / "ground_truth" / "sample_flight_gcps.json"
    evaluator = GeorefEvaluator(target_error_m=settings.target_georef_error_m)
    intrinsics, observations = evaluator.load_observations_from_json(gcp_path)
    report = evaluator.evaluate(intrinsics, observations)
    csv_path = evaluator.export_csv_report(report, settings.outputs_dir)
    payload = report.to_chart_payload()
    payload["csv_report_path"] = csv_path.name
    return payload


def project_pixel_endpoint(payload: dict[str, Any]) -> dict[str, Any]:
    """Project a single UAV pixel to WGS84 with propagated 95% uncertainty."""
    intrinsics = CameraIntrinsics(
        image_width_px=int(payload.get("image_width_px", 1920)),
        image_height_px=int(payload.get("image_height_px", 1080)),
        focal_length_mm=float(payload.get("focal_length_mm", 24.0)),
        sensor_width_mm=float(payload.get("sensor_width_mm", 36.0)),
        sensor_height_mm=float(payload.get("sensor_height_mm", 20.25)),
    )
    pose = UAVPose(
        latitude=float(payload["latitude"]),
        longitude=float(payload["longitude"]),
        altitude_agl_m=float(payload["altitude_agl_m"]),
        yaw_deg=float(payload.get("yaw_deg", 0.0)),
        pitch_deg=float(payload.get("pitch_deg", -90.0)),
        roll_deg=float(payload.get("roll_deg", 0.0)),
    )
    noise = SensorNoiseModel()
    res = georeference_with_uncertainty(
        float(payload["pixel_u"]),
        float(payload["pixel_v"]),
        pose,
        intrinsics,
        noise_model=noise,
    )
    return {
        "latitude": round(res.georef.latitude, 7),
        "longitude": round(res.georef.longitude, 7),
        "east_offset_m": round(res.georef.east_offset_m, 3),
        "north_offset_m": round(res.georef.north_offset_m, 3),
        "slant_range_m": round(res.georef.slant_range_m, 2),
        "confidence_radius_95_m": round(res.uncertainty.confidence_radius_95_m, 3),
        "uncertainty_tier": res.uncertainty.uncertainty_tier,
    }
