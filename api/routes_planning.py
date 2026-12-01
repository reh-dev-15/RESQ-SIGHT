"""Multi-agent planning, what-if simulation, and commander decision endpoints."""

from __future__ import annotations

from typing import Any

from agents.coordinator import CoordinatorAgent
from agents.schemas import CommanderDecision, MissionPlan
from config.settings import get_settings

_ACTIVE_PLAN: MissionPlan | None = None


def run_mission_planning(
    edge_mode: bool | None = None,
    available_teams: int | None = None,
    blocked_edges: list[str] | None = None,
    use_llm: bool = False,
) -> dict[str, Any]:
    """Execute full CoordinatorAgent pipeline (supports What-If simulation parameters)."""
    global _ACTIVE_PLAN
    coordinator = CoordinatorAgent(settings=get_settings(), use_llm=use_llm)
    manual_blocks = set(blocked_edges or [])
    plan = coordinator.run_pipeline(
        edge_mode=edge_mode,
        available_teams_override=available_teams,
        manual_blocked_edge_ids=manual_blocks,
    )
    _ACTIVE_PLAN = plan
    return plan.to_dict()


def submit_commander_decision(payload: dict[str, Any]) -> dict[str, Any]:
    """Apply and audit-log commander Approve/Reject/Edit action."""
    global _ACTIVE_PLAN
    if _ACTIVE_PLAN is None:
        run_mission_planning()
    assert _ACTIVE_PLAN is not None
    decision = CommanderDecision(
        assignment_id=str(payload["assignment_id"]),
        action=str(payload["action"]),
        note=str(payload.get("note", "")),
        override_zone_id=payload.get("override_zone_id"),
    )
    updated = CoordinatorAgent.apply_commander_decision(_ACTIVE_PLAN, decision)
    _ACTIVE_PLAN = updated
    return updated.to_dict()
