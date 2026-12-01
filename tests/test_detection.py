"""Tests for YOLO detection pipeline, frame subsampling, edge mode, satellite change detection, and exports."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from detection import (
    SatelliteChangeDetector,
    SatelliteTileInput,
    YOLODetector,
    export_detections_csv,
    export_detections_geojson,
)
from georef import CameraIntrinsics, GeorefValidationError, UAVPose
from detection.detector import FrameTelemetry


class TestDetectionAndExports(unittest.TestCase):
    """Verify frame subsampling, EDGE_MODE, satellite change detection, and GeoJSON/CSV exports."""

    def setUp(self) -> None:
        self.intrinsics = CameraIntrinsics(1920, 1080, 24.0, 36.0, 20.25)
        self.frames = [
            FrameTelemetry(
                frame_id=f"F-{i:02d}",
                timestamp_iso="2026-11-30T14:00:00Z",
                pose=UAVPose(19.814, 85.832, 105.0, yaw_deg=0.0, pitch_deg=-85.0, roll_deg=0.0),
                raw_detections=(
                    {"class_name": "person", "confidence": 0.9, "bbox_xyxy": [900, 500, 950, 580]},
                    {"class_name": "flooded_area", "confidence": 0.92, "bbox_xyxy": [700, 420, 1100, 720]},
                ),
            )
            for i in range(6)
        ]

    def test_frame_subsampling_and_edge_mode_telemetry(self) -> None:
        detector = YOLODetector()
        dets_std, tel_std = detector.process_frames(self.frames, self.intrinsics, edge_mode=False, subsample_every_n=1)
        dets_edge, tel_edge = detector.process_frames(self.frames, self.intrinsics, edge_mode=True, subsample_every_n=3)

        self.assertEqual(tel_std.frames_processed, 6)
        self.assertEqual(len(dets_std), 12)
        self.assertEqual(tel_edge.frames_processed, 2)
        self.assertEqual(tel_edge.model_name, "yolov8n.pt")
        self.assertEqual(tel_edge.imgsz, 640)
        self.assertGreater(tel_edge.fps, tel_std.fps)

    def test_satellite_change_detection_flags_flood(self) -> None:
        tiles = [
            SatelliteTileInput(
                tile_id="T1",
                zone_id="ZONE-1",
                center_lat=19.815,
                center_lon=85.833,
                radius_m=80.0,
                pre_mean_rgb=(120, 130, 115),
                post_mean_rgb=(50, 88, 145),
                structural_change_ratio=0.72,
                water_index_delta=0.61,
            )
        ]
        zones, dets = SatelliteChangeDetector().detect_changes(tiles)
        self.assertEqual(len(zones), 1)
        self.assertEqual(zones[0].damage_class, "flooded_area")
        self.assertEqual(dets[0].source_type, "satellite_change")

    def test_geojson_and_csv_export_and_path_traversal_guard(self) -> None:
        detector = YOLODetector()
        dets, _ = detector.process_frames(self.frames[:1], self.intrinsics, subsample_every_n=1)
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            gj_path = export_detections_geojson(dets, out_dir)
            csv_path = export_detections_csv(dets, out_dir)
            gj = json.loads(gj_path.read_text(encoding="utf-8"))
            self.assertEqual(gj["type"], "FeatureCollection")
            self.assertEqual(len(gj["features"]), 2)
            with csv_path.open("r", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2)
            self.assertIn("confidence_radius_95_m", rows[0])

            with self.assertRaises(GeorefValidationError):
                export_detections_csv(dets, out_dir, filename="bad.txt")

    def test_sar_vv_backscatter_and_mp4_export_and_benchmarks(self) -> None:
        from detection.detector import get_detection_benchmarks
        from detection.video_exporter import export_annotated_mp4

        tiles = [
            SatelliteTileInput(
                tile_id="T-SAR",
                zone_id="ZONE-SAR",
                center_lat=13.0085,
                center_lon=80.2312,
                radius_m=90.0,
                pre_mean_rgb=(116, 128, 110),
                post_mean_rgb=(54, 88, 142),
                structural_change_ratio=0.77,
                water_index_delta=0.66,
                pre_vv_db=-10.9,
                post_vv_db=-19.2,
            )
        ]
        zones, _ = SatelliteChangeDetector().detect_changes(tiles)
        self.assertTrue(zones[0].sar_flood_flagged)
        self.assertLessEqual(zones[0].sar_delta_db, -8.0)

        bm = get_detection_benchmarks(edge_mode=True)
        self.assertGreater(bm["model_metrics"]["overall_map_50"], 0.7)
        self.assertGreaterEqual(len(bm["edge_profiles"]), 3)

        detector = YOLODetector()
        dets, _ = detector.process_frames(self.frames[:2], self.intrinsics, subsample_every_n=1)
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = export_annotated_mp4(self.frames[:2], dets, Path(tmp), filename="test_uav.mp4")
            self.assertIsNotNone(mp4)
            assert mp4 is not None
            self.assertTrue(mp4.is_file())
            self.assertGreater(mp4.stat().st_size, 5000)
            header = mp4.read_bytes()[:12]
            self.assertEqual(header[4:8], b"ftyp")


if __name__ == "__main__":
    unittest.main()
