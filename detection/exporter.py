"""RFC 7946 GeoJSON and RFC 4180 CSV exporters with strict path-traversal guards."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from detection.detector import DetectionRecord
from georef.camera_model import GeorefValidationError


def _safe_output_path(output_dir: Path, filename: str, expected_ext: str) -> Path:
    safe_name = Path(filename).name
    if not safe_name.endswith(expected_ext) or safe_name in {"", ".", ".."}:
        raise GeorefValidationError(f"Unsafe output filename {filename!r}; expected {expected_ext}")
    output_dir.mkdir(parents=True, exist_ok=True)
    resolved_dir = output_dir.resolve()
    resolved_file = (resolved_dir / safe_name).resolve()
    if resolved_file.parent != resolved_dir:
        raise GeorefValidationError("Path traversal detected in export target")
    return resolved_file


def detections_to_geojson_dict(detections: list[DetectionRecord]) -> dict[str, Any]:
    """Serialize georeferenced detections into an RFC 7946 GeoJSON FeatureCollection."""
    features: list[dict[str, Any]] = []
    for det in detections:
        features.append(
            {
                "type": "Feature",
                "id": det.detection_id,
                "geometry": {
                    "type": "Point",
                    "coordinates": [det.longitude, det.latitude],
                },
                "properties": {
                    "detection_id": det.detection_id,
                    "frame_id": det.frame_id,
                    "timestamp_iso": det.timestamp_iso,
                    "class": det.class_name,
                    "confidence": det.confidence,
                    "bbox_xyxy": list(det.bbox_xyxy),
                    "confidence_radius_95_m": det.confidence_radius_95_m,
                    "uncertainty_tier": det.uncertainty_tier,
                    "source_type": det.source_type,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def export_detections_geojson(
    detections: list[DetectionRecord],
    output_dir: Path,
    filename: str = "detections.geojson",
) -> Path:
    """Write detections to a validated GeoJSON file inside output_dir."""
    out_path = _safe_output_path(output_dir, filename, ".geojson")
    payload = detections_to_geojson_dict(detections)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path


def export_detections_csv(
    detections: list[DetectionRecord],
    output_dir: Path,
    filename: str = "detections.csv",
) -> Path:
    """Write detections to an RFC 4180 CSV file inside output_dir."""
    out_path = _safe_output_path(output_dir, filename, ".csv")
    fieldnames = [
        "detection_id",
        "frame_id",
        "timestamp_iso",
        "class",
        "confidence",
        "bbox_x1",
        "bbox_y1",
        "bbox_x2",
        "bbox_y2",
        "latitude",
        "longitude",
        "confidence_radius_95_m",
        "uncertainty_tier",
        "source_type",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for det in detections:
            writer.writerow(
                {
                    "detection_id": det.detection_id,
                    "frame_id": det.frame_id,
                    "timestamp_iso": det.timestamp_iso,
                    "class": det.class_name,
                    "confidence": det.confidence,
                    "bbox_x1": det.bbox_xyxy[0],
                    "bbox_y1": det.bbox_xyxy[1],
                    "bbox_x2": det.bbox_xyxy[2],
                    "bbox_y2": det.bbox_xyxy[3],
                    "latitude": det.latitude,
                    "longitude": det.longitude,
                    "confidence_radius_95_m": det.confidence_radius_95_m,
                    "uncertainty_tier": det.uncertainty_tier,
                    "source_type": det.source_type,
                }
            )
    return out_path
