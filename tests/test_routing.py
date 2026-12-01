"""Tests for road network graph blocking, facility proximity, and hazard-aware rerouting."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from detection.detector import DetectionRecord
from geo import DisasterRouter, Facility, RoadNetwork, SpatialAnalyzer


class TestRoutingAndRoadBlocking(unittest.TestCase):
    """Verify blocked roads are cut from graph and routes recompute around hazards."""

    def setUp(self) -> None:
        scene_path = Path(__file__).resolve().parent.parent / "data" / "geojson" / "sample_disaster_scene.json"
        scene = json.loads(scene_path.read_text(encoding="utf-8"))
        self.network = RoadNetwork.from_scene_dict(scene["road_network"])
        self.facilities = [
            Facility(**f) for f in scene["facilities"]
        ]

    def test_road_blocking_forces_detour(self) -> None:
        # Place a flooded detection directly on Ward 4 Causeway midpoint (between N2 and N4)
        n2 = self.network.nodes["N2"]
        n4 = self.network.nodes["N4"]
        mid_lat = 0.5 * (n2.lat + n4.lat)
        mid_lon = 0.5 * (n2.lon + n4.lon)

        hazard = DetectionRecord(
            detection_id="HAZ-01",
            frame_id="F1",
            timestamp_iso="2026-11-30T14:00:00Z",
            class_name="flooded_area",
            confidence=0.95,
            bbox_xyxy=(0, 0, 100, 100),
            latitude=mid_lat,
            longitude=mid_lon,
            confidence_radius_95_m=12.0,
            uncertainty_tier="MODERATE",
        )
        analyzer = SpatialAnalyzer()
        blocked_net, assessments = analyzer.apply_hazard_blocks(self.network, [hazard])
        self.assertTrue(any(a.edge_id == "E4" for a in assessments))

        router = DisasterRouter(blocked_net)
        cmp = router.compare_route("N1", "N4", speed_kmh=35.0)
        self.assertIsNotNone(cmp.baseline_route)
        self.assertIsNotNone(cmp.hazard_route)
        self.assertTrue(cmp.rerouted_around_blocks)
        self.assertGreater(cmp.detour_delta_m, 0.0)
        self.assertNotEqual(cmp.baseline_route.path_node_ids, cmp.hazard_route.path_node_ids)

    def test_uncertainty_buffer_expands_road_block_reach(self) -> None:
        # Place detection 50 m perpendicular to E4 (N2->N4 runs NE, so perpendicular normal is NW)
        from geo.spatial_index import point_to_segment_distance_m
        n2 = self.network.nodes["N2"]
        n4 = self.network.nodes["N4"]
        mid_lat = 0.5 * (n2.lat + n4.lat)
        mid_lon = 0.5 * (n2.lon + n4.lon)
        test_lat = mid_lat + (46.0 / 111320.0)
        test_lon = mid_lon - (34.0 / (111320.0 * 0.9408))
        perp_dist = point_to_segment_distance_m(test_lat, test_lon, n2.lat, n2.lon, n4.lat, n4.lon)
        self.assertGreater(perp_dist, 44.0)
        self.assertLess(perp_dist, 65.0)

        low_unc = DetectionRecord(
            "D-LOW", "F1", "2026-11-30T14:00:00Z", "flooded_area", 0.9, (0, 0, 10, 10),
            test_lat, test_lon, confidence_radius_95_m=1.5, uncertainty_tier="LOW"
        )
        high_unc = DetectionRecord(
            "D-HIGH", "F1", "2026-11-30T14:00:00Z", "flooded_area", 0.9, (0, 0, 10, 10),
            test_lat, test_lon, confidence_radius_95_m=24.0, uncertainty_tier="HIGH"
        )

        analyzer = SpatialAnalyzer()
        _, b_low = analyzer.apply_hazard_blocks(self.network, [low_unc])
        _, b_high = analyzer.apply_hazard_blocks(self.network, [high_unc])
        self.assertFalse(any(a.edge_id == "E4" for a in b_low))
        self.assertTrue(any(a.edge_id == "E4" for a in b_high))

    def test_nearest_hospital_query(self) -> None:
        analyzer = SpatialAnalyzer()
        nearest = analyzer.find_nearby_facilities(19.814, 85.831, self.facilities, facility_type="hospital", limit=1)
        self.assertEqual(len(nearest), 1)
        self.assertEqual(nearest[0][0].facility_type, "hospital")


if __name__ == "__main__":
    unittest.main()
