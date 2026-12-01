"""End-to-end and unit tests for the 6 ResQ-Sight agents, What-If simulation, and Commander loop."""

from __future__ import annotations

import unittest

from agents import CommanderDecision, CoordinatorAgent


class TestMultiAgentPipeline(unittest.TestCase):
    """Verify full offline pipeline on bundled sample data, audit trail, SMS alerts, and commander overrides."""

    def test_end_to_end_pipeline_on_sample_scene(self) -> None:
        coordinator = CoordinatorAgent(use_llm=False)
        plan = coordinator.run_pipeline(export_records=True)

        self.assertEqual(plan.incident_id, "TN-NE-MONSOON-2026-04")
        self.assertGreaterEqual(plan.image_summary.total_detections, 10)
        self.assertEqual(len(plan.priorities), 4)
        self.assertGreaterEqual(len(plan.assignments), 4)
        self.assertGreaterEqual(len(plan.audit_trail), 5)
        self.assertIsNotNone(plan.optimization_summary)
        self.assertLessEqual(
            plan.optimization_summary.optimal_total_eta_min,
            plan.optimization_summary.greedy_total_eta_min,
        )
        self.assertIsNotNone(plan.agent_disagreement)
        self.assertEqual(plan.agent_disagreement.final_status, "RECOVERED_CONSERVATIVE_BUFFER")
        self.assertIsNotNone(plan.llm_comparison)

        # Verify all 4 alert languages respect 160-char SMS length limit
        for lang in ("en", "ta", "hi", "es"):
            self.assertIn(lang, plan.alerts)
            for msg in plan.alerts[lang]:
                self.assertLessEqual(msg.char_count, 160)

    def test_what_if_simulation_and_commander_override(self) -> None:
        coordinator = CoordinatorAgent(use_llm=False)
        limited_plan = coordinator.run_pipeline(
            available_teams_override=2,
            manual_blocked_edge_ids={"E4", "E10"},
            export_records=False,
        )
        self.assertLessEqual(len(limited_plan.assignments), 2)
        blocked_ids = {b.edge_id for b in limited_plan.blocked_edges}
        self.assertIn("E4", blocked_ids)
        self.assertIn("E10", blocked_ids)

        first_id = limited_plan.assignments[0].assignment_id
        updated = coordinator.apply_commander_decision(
            limited_plan,
            CommanderDecision(assignment_id=first_id, action="APPROVE", note="Verified by IC"),
        )
        self.assertEqual(updated.assignments[0].status, "APPROVED")
        self.assertEqual(updated.audit_trail[-1].agent_name, "CommanderHumanInTheLoop")


if __name__ == "__main__":
    unittest.main()
