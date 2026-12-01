"""Tests for explainable priority scoring formula and deterministic ranking."""

from __future__ import annotations

import unittest

from agents.prioritisation import PrioritisationAgent, PrioritisationInput
from agents.schemas import SpatialAssessment, ZoneDamageReport, ZoneSpatialStatus
from geo import RoadNetwork
from geo.routing import RouteComparison
from geo.spatial_index import PopulationZone


class TestPriorityScoring(unittest.TestCase):
    """Verify priority formula monotonicity, breakdown math, and non-color labels."""

    def test_higher_damage_and_inaccessibility_ranks_higher(self) -> None:
        zones = [
            PopulationZone("Z1", "Severe Cut-Off Ward", 19.816, 85.833, "N4", 600, 1.3, "Hospital nearby"),
            PopulationZone("Z2", "Minor Clear Sector", 19.818, 85.831, "N5", 200, 0.9, "Elevated"),
        ]
        dmg = [
            ZoneDamageReport("Z1", "Severe Cut-Off Ward", 8.5, 0.85, 3, 2, 4, 1, 7.0, 9.5, "SEVERE"),
            ZoneDamageReport("Z2", "Minor Clear Sector", 2.2, 0.22, 0, 0, 1, 1, 0.0, 4.0, "MINOR"),
        ]
        dummy_cmp_hard = RouteComparison("N8", "N4", None, None, True, 500.0, 1.25)
        dummy_cmp_easy = RouteComparison("N8", "N5", None, None, False, 0.0, 0.35)
        spatial = SpatialAssessment(
            blocked_edges=[],
            zone_statuses={
                "Z1": ZoneSpatialStatus("Z1", "Hospital", 400.0, "Shelter", 300.0, dummy_cmp_hard, dummy_cmp_hard, 1.25, "REROUTED_DETOUR"),
                "Z2": ZoneSpatialStatus("Z2", "Hospital", 600.0, "Shelter", 200.0, dummy_cmp_easy, dummy_cmp_easy, 0.35, "PASSABLE"),
            },
            updated_network=RoadNetwork(),
        )
        agent = PrioritisationAgent()
        ranked, _ = agent.run_deterministic(PrioritisationInput(zones, dmg, spatial, hours_since_onset=4.0))

        self.assertEqual(ranked[0].zone_id, "Z1")
        self.assertGreater(ranked[0].priority_score, ranked[1].priority_score)
        self.assertIn(ranked[0].priority_level, {"CRITICAL", "HIGH"})
        self.assertTrue(len(ranked[0].priority_icon) >= 3)
        # Explainable breakdown sum matches total_score (within clamping at 100)
        b = ranked[0].breakdown
        expected = min(100.0, round(b.multiplicative_core_points + b.time_factor_points + b.uncertainty_caution_points, 1))
        self.assertAlmostEqual(b.total_score, expected, places=1)


if __name__ == "__main__":
    unittest.main()
