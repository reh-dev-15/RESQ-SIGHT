"""Unit and accuracy evaluation tests for the ResQ-Sight georeferencing module.

Compatible with both `pytest` and Python's built-in `unittest` runner.
"""

from __future__ import annotations

import csv
import math
import tempfile
import unittest
from pathlib import Path

from georef import (
    CameraIntrinsics,
    GeorefEvaluator,
    GeorefValidationError,
    RayHorizonError,
    SensorNoiseModel,
    UAVPose,
    enu_offset_to_wgs84,
    georeference_with_uncertainty,
    haversine_distance_m,
    propagate_georef_uncertainty,
    raycast_bbox_center,
    raycast_pixel_to_ground,
    wgs84_to_enu_offset,
)


class TestGeoreferencingMath(unittest.TestCase):
    """Verify exact 3D raycasting, rotations, and WGS84 conversions against known ground truth."""

    def setUp(self) -> None:
        # 1920x1080 sensor: fx = (24/36)*1920 = 1280 px, fy = (24/20.25)*1080 = 1280 px
        self.intrinsics = CameraIntrinsics(
            image_width_px=1920,
            image_height_px=1080,
            focal_length_mm=24.0,
            sensor_width_mm=36.0,
            sensor_height_mm=20.25,
        )
        self.origin_lat = 19.8135
        self.origin_lon = 85.8312

    def test_nadir_center_pixel_matches_uav_gnss(self) -> None:
        pose = UAVPose(self.origin_lat, self.origin_lon, altitude_agl_m=100.0, yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0)
        res = raycast_pixel_to_ground(960.0, 540.0, pose, self.intrinsics)
        self.assertAlmostEqual(res.east_offset_m, 0.0, places=5)
        self.assertAlmostEqual(res.north_offset_m, 0.0, places=5)
        self.assertAlmostEqual(res.slant_range_m, 100.0, places=5)
        self.assertAlmostEqual(res.latitude, self.origin_lat, places=7)
        self.assertAlmostEqual(res.longitude, self.origin_lon, places=7)

    def test_nadir_off_center_pixel_analytical_offsets(self) -> None:
        pose = UAVPose(self.origin_lat, self.origin_lon, altitude_agl_m=100.0, yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0)
        # +320 px right with fx=1280 at 100 m AGL -> +25.0 m East
        res_right = raycast_pixel_to_ground(1280.0, 540.0, pose, self.intrinsics)
        self.assertAlmostEqual(res_right.east_offset_m, 25.0, places=4)
        self.assertAlmostEqual(res_right.north_offset_m, 0.0, places=4)

        # -240 px up (v=300) with fy=1280 at 100 m AGL -> +18.75 m North
        res_top = raycast_pixel_to_ground(960.0, 300.0, pose, self.intrinsics)
        self.assertAlmostEqual(res_top.east_offset_m, 0.0, places=4)
        self.assertAlmostEqual(res_top.north_offset_m, 18.75, places=4)

    def test_yaw_90_rotates_image_top_to_east(self) -> None:
        pose = UAVPose(self.origin_lat, self.origin_lon, altitude_agl_m=100.0, yaw_deg=90.0, pitch_deg=-90.0, roll_deg=0.0)
        res = raycast_pixel_to_ground(960.0, 300.0, pose, self.intrinsics)
        self.assertAlmostEqual(res.east_offset_m, 18.75, places=4)
        self.assertAlmostEqual(res.north_offset_m, 0.0, places=4)

    def test_oblique_45_deg_pitch_forward_distance(self) -> None:
        pose = UAVPose(self.origin_lat, self.origin_lon, altitude_agl_m=100.0, yaw_deg=0.0, pitch_deg=-45.0, roll_deg=0.0)
        res = raycast_pixel_to_ground(960.0, 540.0, pose, self.intrinsics)
        self.assertAlmostEqual(res.east_offset_m, 0.0, places=4)
        self.assertAlmostEqual(res.north_offset_m, 100.0, places=4)
        self.assertAlmostEqual(res.slant_range_m, 100.0 * math.sqrt(2.0), places=4)

    def test_wgs84_enu_roundtrip_submillimeter(self) -> None:
        lat, lon = enu_offset_to_wgs84(self.origin_lat, self.origin_lon, east_m=420.5, north_m=-315.25)
        e_back, n_back = wgs84_to_enu_offset(self.origin_lat, self.origin_lon, lat, lon)
        self.assertAlmostEqual(e_back, 420.5, places=3)
        self.assertAlmostEqual(n_back, -315.25, places=3)

    def test_bbox_bottom_center_projection(self) -> None:
        pose = UAVPose(self.origin_lat, self.origin_lon, altitude_agl_m=128.0, yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0)
        # x center = 960, y bottom = 640 (+100 px down from center -> -10 m North at alt=128m, fy=1280)
        res = raycast_bbox_center((910.0, 500.0, 1010.0, 640.0), pose, self.intrinsics, use_bottom_center=True)
        self.assertAlmostEqual(res.east_offset_m, 0.0, places=4)
        self.assertAlmostEqual(res.north_offset_m, -10.0, places=4)


class TestUncertaintyPropagation(unittest.TestCase):
    """Verify covariance propagation from GNSS, altitude, and IMU attitude noise."""

    def setUp(self) -> None:
        self.intrinsics = CameraIntrinsics(1920, 1080, 24.0, 36.0, 20.25)

    def test_pure_gnss_noise_at_nadir_center(self) -> None:
        pose = UAVPose(19.8135, 85.8312, altitude_agl_m=100.0, yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0)
        noise = SensorNoiseModel(gnss_horizontal_sigma_m=2.0, altitude_sigma_m=0.0, yaw_sigma_deg=0.0, pitch_sigma_deg=0.0, roll_sigma_deg=0.0)
        est = propagate_georef_uncertainty(960.0, 540.0, pose, self.intrinsics, noise)
        self.assertAlmostEqual(est.sigma_east_m, 2.0, places=4)
        self.assertAlmostEqual(est.sigma_north_m, 2.0, places=4)
        self.assertAlmostEqual(est.confidence_radius_95_m, 2.4477468 * 2.0, places=3)

    def test_oblique_angle_increases_uncertainty_radius(self) -> None:
        nadir = UAVPose(19.8135, 85.8312, altitude_agl_m=120.0, yaw_deg=0.0, pitch_deg=-90.0, roll_deg=0.0)
        oblique = UAVPose(19.8135, 85.8312, altitude_agl_m=120.0, yaw_deg=0.0, pitch_deg=-35.0, roll_deg=0.0)
        noise = SensorNoiseModel()
        u_nadir = georeference_with_uncertainty(960.0, 540.0, nadir, self.intrinsics, noise)
        u_oblique = georeference_with_uncertainty(960.0, 540.0, oblique, self.intrinsics, noise)
        self.assertGreater(u_oblique.uncertainty.confidence_radius_95_m, u_nadir.uncertainty.confidence_radius_95_m)


class TestValidationAndSecurity(unittest.TestCase):
    """Verify coordinate bounds, horizon guards, and safe path handling."""

    def setUp(self) -> None:
        self.intrinsics = CameraIntrinsics(1920, 1080, 24.0, 36.0, 20.25)

    def test_invalid_coordinates_rejected(self) -> None:
        with self.assertRaises(GeorefValidationError):
            UAVPose(95.0, 85.0, 100.0)
        with self.assertRaises(GeorefValidationError):
            UAVPose(19.0, 185.0, 100.0)
        with self.assertRaises(GeorefValidationError):
            UAVPose(19.0, 85.0, -5.0)
        with self.assertRaises(GeorefValidationError):
            UAVPose(float("nan"), 85.0, 100.0)

    def test_pixel_out_of_bounds_rejected(self) -> None:
        pose = UAVPose(19.8, 85.8, 100.0)
        with self.assertRaises(GeorefValidationError):
            raycast_pixel_to_ground(-1.0, 540.0, pose, self.intrinsics)
        with self.assertRaises(GeorefValidationError):
            raycast_pixel_to_ground(2500.0, 540.0, pose, self.intrinsics)

    def test_horizon_ray_rejected(self) -> None:
        # Pitch near 0 at top of image points above horizon
        pose = UAVPose(19.8, 85.8, 100.0, yaw_deg=0.0, pitch_deg=5.0, roll_deg=0.0)
        with self.assertRaises(RayHorizonError):
            raycast_pixel_to_ground(960.0, 100.0, pose, self.intrinsics)

    def test_csv_export_blocks_unsafe_filename(self) -> None:
        evaluator = GeorefEvaluator(target_error_m=10.0)
        sample_path = Path(__file__).resolve().parent.parent / "data" / "ground_truth" / "sample_flight_gcps.json"
        cam, obs = evaluator.load_observations_from_json(sample_path)
        report = evaluator.evaluate(cam, obs)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(GeorefValidationError):
                evaluator.export_csv_report(report, Path(tmp), filename="bad.exe")


class TestAccuracyEvaluation(unittest.TestCase):
    """Evaluate sample synthetic flight against the 10 m positional accuracy target."""

    def test_sample_flight_meets_10m_target_and_exports_csv(self) -> None:
        sample_path = Path(__file__).resolve().parent.parent / "data" / "ground_truth" / "sample_flight_gcps.json"
        evaluator = GeorefEvaluator(target_error_m=10.0)
        intrinsics, observations = evaluator.load_observations_from_json(sample_path)
        report = evaluator.evaluate(intrinsics, observations)

        self.assertEqual(report.total_points, 12)
        self.assertTrue(report.meets_target, f"Mean error {report.mean_error_m:.2f}m exceeded 10m target")
        self.assertLess(report.mean_error_m, 10.0)
        self.assertGreaterEqual(report.containment_95_pct, 80.0)

        chart_payload = report.to_chart_payload()
        self.assertIn("summary", chart_payload)
        self.assertEqual(len(chart_payload["points"]), 12)

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = evaluator.export_csv_report(report, Path(tmp), "eval_report.csv")
            self.assertTrue(csv_path.is_file())
            with csv_path.open("r", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 12)
            self.assertIn("error_m", rows[0])
            self.assertIn("confidence_radius_95_m", rows[0])
            self.assertGreater(haversine_distance_m(19.8135, 85.8312, 19.8145, 85.8312), 100.0)

    def test_noise_stress_test_and_95_calibration_coverage(self) -> None:
        sample_path = Path(__file__).resolve().parent.parent / "data" / "ground_truth" / "sample_flight_gcps.json"
        evaluator = GeorefEvaluator(target_error_m=10.0)
        intrinsics, observations = evaluator.load_observations_from_json(sample_path)
        nominal = evaluator.evaluate(intrinsics, observations)
        stress = evaluator.run_noise_stress_test(intrinsics, observations, trials=20, seed=42)

        self.assertEqual(stress.total_observations, 240)
        self.assertGreater(stress.mean_error_m, nominal.mean_error_m)
        self.assertLess(stress.mean_error_m, 10.0)
        self.assertTrue(stress.meets_target_10m)
        self.assertGreaterEqual(stress.containment_95_pct, 90.0)


if __name__ == "__main__":
    unittest.main()
