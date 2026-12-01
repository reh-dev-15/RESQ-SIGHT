"""PrioritisationAgent: transparent, explainable disaster zone urgency ranking."""

from __future__ import annotations

from dataclasses import dataclass

from agents.base import BaseAgent
from agents.schemas import (
    PriorityTermBreakdown,
    SpatialAssessment,
    ZoneDamageReport,
    ZonePriority,
)
from geo.spatial_index import PopulationZone


@dataclass(frozen=True)
class PrioritisationInput:
    """Inputs for transparent multi-factor zone urgency calculation."""

    zones: list[PopulationZone]
    damage_reports: list[ZoneDamageReport]
    spatial_assessment: SpatialAssessment
    hours_since_onset: float


class PrioritisationAgent(BaseAgent[PrioritisationInput, list[ZonePriority]]):
    """Ranks zones using damage * people * vulnerability * inaccessibility + time + uncertainty."""

    name = "PrioritisationAgent"

    @staticmethod
    def _classify_priority(score: float) -> tuple[str, str]:
        if score >= 75.0:
            return "CRITICAL", "[!]"
        if score >= 52.0:
            return "HIGH", "[^]"
        if score >= 30.0:
            return "MODERATE", "[*]"
        return "LOW", "[-]"

    def run_deterministic(
        self, payload: PrioritisationInput
    ) -> tuple[list[ZonePriority], str]:
        damage_by_zone = {r.zone_id: r for r in payload.damage_reports}
        max_pop = max((z.population_exposed for z in payload.zones), default=1)
        time_factor_points = round(min(15.0, max(0.0, payload.hours_since_onset * 2.2)), 2)

        unranked: list[ZonePriority] = []
        for zone in payload.zones:
            dmg = damage_by_zone.get(zone.zone_id)
            spatial = payload.spatial_assessment.zone_statuses.get(zone.zone_id)
            if dmg is None or spatial is None:
                continue

            # Transparent normalized factors
            s_term = round(dmg.normalized_severity, 3)  # 0.15 .. 1.0
            p_term = round(
                max(0.2, min(1.0, (zone.population_exposed + dmg.people_detected * 35) / max(1, max_pop))),
                3,
            )
            v_term = round(max(0.5, min(1.5, zone.vulnerability_index)), 3)
            i_term = round(max(0.25, min(1.45, spatial.inaccessibility_factor)), 3)

            # Multiplicative core scaled onto 0..85 range
            core_raw = s_term * p_term * v_term * i_term * 115.0
            core_points = round(min(82.0, core_raw), 2)

            # Differentiator A: positional uncertainty bonus for safety-critical caution
            unc_points = round(min(5.0, dmg.uncertainty_penalty_m * 0.35), 2)

            total = round(min(100.0, core_points + time_factor_points + unc_points), 1)
            level, icon = self._classify_priority(total)

            breakdown = PriorityTermBreakdown(
                damage_severity_term=s_term,
                people_at_risk_term=p_term,
                vulnerability_term=v_term,
                inaccessibility_term=i_term,
                multiplicative_core_points=core_points,
                time_factor_points=time_factor_points,
                uncertainty_caution_points=unc_points,
                total_score=total,
            )

            explanation = (
                f"{zone.name} scored {total:.1f}/100 ({level} {icon}): "
                f"Severity {s_term:.2f} × Risk {p_term:.2f} × Vulnerability {v_term:.2f} × "
                f"Inaccessibility {i_term:.2f} = {core_points:.1f} pts, plus +{time_factor_points:.1f} time urgency "
                f"and +{unc_points:.1f} georef uncertainty buffer (±{dmg.uncertainty_penalty_m:.1f}m). "
                f"Access status: {spatial.access_status.replace('_', ' ').lower()}."
            )

            unranked.append(
                ZonePriority(
                    rank=0,
                    zone_id=zone.zone_id,
                    zone_name=zone.name,
                    priority_score=total,
                    priority_level=level,
                    priority_icon=icon,
                    breakdown=breakdown,
                    explanation=explanation,
                )
            )

        unranked.sort(key=lambda z: z.priority_score, reverse=True)
        ranked = [
            ZonePriority(
                rank=idx,
                zone_id=z.zone_id,
                zone_name=z.zone_name,
                priority_score=z.priority_score,
                priority_level=z.priority_level,
                priority_icon=z.priority_icon,
                breakdown=z.breakdown,
                explanation=z.explanation,
            )
            for idx, z in enumerate(unranked, start=1)
        ]

        top_str = (
            f"#1 {ranked[0].zone_name} ({ranked[0].priority_score:.1f} {ranked[0].priority_level})"
            if ranked
            else "None"
        )
        reasoning = (
            f"Computed transparent multiplicative priority scores with time (+{time_factor_points:.1f}) "
            f"and uncertainty-caution terms across {len(ranked)} zones. Top priority: {top_str}."
        )
        return ranked, reasoning
