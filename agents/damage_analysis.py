"""DamageAnalysisAgent: scores building and flood damage severity per assessment zone."""

from __future__ import annotations

import statistics

from agents.base import BaseAgent
from agents.schemas import DamageAnalysisInput, ZoneDamageReport


class DamageAnalysisAgent(BaseAgent[DamageAnalysisInput, list[ZoneDamageReport]]):
    """Computes severity scores [0..10] from UAV damage boxes, flood presence, and satellite change."""

    name = "DamageAnalysisAgent"

    @staticmethod
    def _severity_label(score: float) -> str:
        if score >= 7.5:
            return "SEVERE"
        if score >= 5.0:
            return "MAJOR"
        if score >= 2.5:
            return "MODERATE"
        return "MINOR"

    def run_deterministic(
        self, payload: DamageAnalysisInput
    ) -> tuple[list[ZoneDamageReport], str]:
        sat_by_zone = {cz.zone_id: cz.severity_score for cz in payload.change_zones}
        reports: list[ZoneDamageReport] = []

        for zone in payload.zones:
            dets = payload.zone_detections.get(zone.zone_id, [])
            dmg_bldg = sum(1 for d in dets if d.class_name == "damaged_building")
            flooded = sum(1 for d in dets if d.class_name == "flooded_area")
            people = sum(1 for d in dets if d.class_name == "person")
            vehicles = sum(1 for d in dets if d.class_name == "vehicle")
            sat_sev = sat_by_zone.get(zone.zone_id, 0.0)
            avg_unc = (
                statistics.fmean(d.confidence_radius_95_m for d in dets) if dets else 5.0
            )

            # Weighted structural + flood + satellite index on 0..10 scale
            uav_component = min(6.5, dmg_bldg * 2.1 + flooded * 1.9 + people * 0.45)
            sat_component = min(3.5, sat_sev * 0.35)
            raw_score = min(10.0, round(uav_component + sat_component, 2))
            norm_sev = round(max(0.15, min(1.0, raw_score / 10.0)), 3)

            reports.append(
                ZoneDamageReport(
                    zone_id=zone.zone_id,
                    zone_name=zone.name,
                    damage_severity_score=raw_score,
                    normalized_severity=norm_sev,
                    damaged_buildings=dmg_bldg,
                    flooded_detections=flooded,
                    people_detected=people,
                    vehicles_detected=vehicles,
                    satellite_severity=round(sat_sev, 2),
                    uncertainty_penalty_m=round(avg_unc, 2),
                    severity_label=self._severity_label(raw_score),
                )
            )

        reports.sort(key=lambda r: r.damage_severity_score, reverse=True)
        top = reports[0] if reports else None
        reasoning = (
            f"Scored {len(reports)} sectors combining UAV damaged buildings, flood extent, "
            f"and satellite change-detection severity. Highest damage: "
            + (f"{top.zone_name} ({top.damage_severity_score:.1f}/10 {top.severity_label})." if top else "None.")
        )
        return reports, reasoning
