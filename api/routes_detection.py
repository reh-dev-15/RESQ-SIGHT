"""Detection ingestion, frame annotation, and GeoJSON/CSV export handlers."""

from __future__ import annotations

import json
from typing import Any

from api.security import RateLimitExceededError, TokenBucketRateLimiter, resolve_safe_path, validate_upload_bytes
from config.settings import get_settings
from detection.change_detection import SatelliteChangeDetector, SatelliteTileInput
from detection.detector import FrameTelemetry, get_detector
from detection.exporter import detections_to_geojson_dict, export_detections_csv, export_detections_geojson
from georef.camera_model import CameraIntrinsics, UAVPose

_UPLOAD_LIMITER = TokenBucketRateLimiter(requests_per_minute=30)


def handle_media_upload(filename: str, raw_bytes: bytes, client_ip: str = "127.0.0.1") -> dict[str, Any]:
    """Validate, rate-limit, and store uploaded UAV or GeoJSON payload safely."""
    settings = get_settings()
    _UPLOAD_LIMITER.check_allowed(client_ip)
    safe_name = validate_upload_bytes(filename, raw_bytes, settings.max_upload_bytes)
    upload_dir = settings.data_dir / "raw"
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = resolve_safe_path(upload_dir, safe_name)
    target.write_bytes(raw_bytes)
    return {
        "status": "accepted",
        "filename": safe_name,
        "bytes_received": len(raw_bytes),
    }


def run_detection_snapshot(edge_mode: bool | None = None) -> dict[str, Any]:
    """Run detection + satellite change detection on the bundled sample scene and export artifacts."""
    settings = get_settings()
    scene_path = settings.data_dir / "geojson" / "sample_disaster_scene.json"
    scene = json.loads(scene_path.read_text(encoding="utf-8"))

    cam_raw = scene["camera_intrinsics"]
    intrinsics = CameraIntrinsics(
        image_width_px=int(cam_raw["image_width_px"]),
        image_height_px=int(cam_raw["image_height_px"]),
        focal_length_mm=float(cam_raw["focal_length_mm"]),
        sensor_width_mm=float(cam_raw["sensor_width_mm"]),
        sensor_height_mm=float(cam_raw["sensor_height_mm"]),
    )
    frames = [
        FrameTelemetry(
            frame_id=str(f["frame_id"]),
            timestamp_iso=str(f["timestamp_iso"]),
            pose=UAVPose(**f["pose"]),
            raw_detections=tuple(f.get("raw_detections", [])),
        )
        for f in scene["uav_frames"]
    ]

    detector = get_detector(settings)
    stride = 2 if (edge_mode if edge_mode is not None else settings.edge_mode) else 1
    uav_dets, telemetry = detector.process_frames(
        frames, intrinsics, edge_mode=edge_mode, subsample_every_n=stride
    )

    from detection.detector import get_detection_benchmarks
    from detection.video_exporter import export_annotated_mp4

    sat_tiles = [
        SatelliteTileInput(
            tile_id=str(t["tile_id"]),
            zone_id=str(t["zone_id"]),
            center_lat=float(t["center_lat"]),
            center_lon=float(t["center_lon"]),
            radius_m=float(t["radius_m"]),
            pre_mean_rgb=tuple(float(v) for v in t["pre_mean_rgb"]),  # type: ignore[arg-type]
            post_mean_rgb=tuple(float(v) for v in t["post_mean_rgb"]),  # type: ignore[arg-type]
            structural_change_ratio=float(t["structural_change_ratio"]),
            water_index_delta=float(t["water_index_delta"]),
            pre_vv_db=float(t.get("pre_vv_db", -11.0)),
            post_vv_db=float(t.get("post_vv_db", -12.0)),
        )
        for t in scene.get("satellite_tiles", [])
    ]
    change_zones, sat_dets = SatelliteChangeDetector().detect_changes(sat_tiles)
    all_dets = uav_dets + sat_dets

    geojson_path = export_detections_geojson(all_dets, settings.outputs_dir)
    csv_path = export_detections_csv(all_dets, settings.outputs_dir)
    mp4_target = settings.outputs_dir / "annotated_uav_demo.mp4"
    if not mp4_target.is_file():
        export_annotated_mp4(frames, uav_dets, settings.outputs_dir, filename="annotated_uav_demo.mp4")

    annotated_frames = [
        {
            "frame_id": frame.frame_id,
            "timestamp_iso": frame.timestamp_iso,
            "svg": detector.render_annotated_frame_svg(frame, uav_dets),
        }
        for frame in frames
    ]

    return {
        "telemetry": {
            "edge_mode": telemetry.edge_mode,
            "model_name": telemetry.model_name,
            "frame_stride": telemetry.frame_stride,
            "imgsz": telemetry.imgsz,
            "frames_processed": telemetry.frames_processed,
            "total_detections": telemetry.total_detections,
            "fps": telemetry.fps,
            "peak_memory_mb": telemetry.peak_memory_mb,
            "backend": telemetry.backend,
        },
        "benchmarks": get_detection_benchmarks(),
        "sar_change_zones": [
            {
                "tile_id": cz.tile_id,
                "zone_id": cz.zone_id,
                "damage_class": cz.damage_class,
                "sar_delta_db": cz.sar_delta_db,
                "sar_post_vv_db": cz.sar_post_vv_db,
                "sar_flood_flagged": cz.sar_flood_flagged,
                "water_index_delta": cz.water_index_delta,
                "severity_score": cz.severity_score,
            }
            for cz in change_zones
        ],
        "geojson": detections_to_geojson_dict(all_dets),
        "satellite_change_count": len(change_zones),
        "annotated_frames": annotated_frames,
        "annotated_video": "annotated_uav_demo.mp4" if mp4_target.is_file() else None,
        "exports": {
            "geojson": geojson_path.name,
            "csv": csv_path.name,
            "video": "annotated_uav_demo.mp4" if mp4_target.is_file() else "",
        },
    }
