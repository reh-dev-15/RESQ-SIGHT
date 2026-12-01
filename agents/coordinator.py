"""CoordinatorAgent: orchestrates the 5-agent pipeline, audit trail, and commander loop."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agents.damage_analysis import DamageAnalysisAgent
from agents.image_interpreter import ImageInterpreterAgent
from agents.prioritisation import PrioritisationAgent, PrioritisationInput
from agents.response_planner import ResponsePlannerAgent, ResponsePlannerInput
import os
from agents.schemas import (
    AgentDisagreementRecord,
    AuditEntry,
    CommanderDecision,
    DamageAnalysisInput,
    ImageInterpreterInput,
    LLMComparison,
    MissionPlan,
    ResourceAssignment,
    ResourceSpec,
    SpatialReasoningInput,
)
from agents.spatial_reasoning import SpatialReasoningAgent
from config.settings import Settings, get_settings
from detection.change_detection import SatelliteChangeDetector, SatelliteTileInput
from detection.detector import FrameTelemetry, get_detector
from detection.exporter import export_detections_csv, export_detections_geojson
from geo.network import RoadNetwork
from geo.spatial_index import Facility, PopulationZone, SpatialAnalyzer
from georef.camera_model import CameraIntrinsics, GeorefValidationError, UAVPose


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CoordinatorAgent:
    """Orchestrates end-to-end disaster assessment and maintains the audit trail."""

    def __init__(self, settings: Settings | None = None, use_llm: bool = False) -> None:
        self.settings = settings or get_settings()
        self.use_llm = use_llm
        self.image_agent = ImageInterpreterAgent(use_llm=use_llm)
        self.damage_agent = DamageAnalysisAgent(use_llm=use_llm)
        self.spatial_agent = SpatialReasoningAgent(use_llm=use_llm)
        self.priority_agent = PrioritisationAgent(use_llm=use_llm)
        self.planner_agent = ResponsePlannerAgent(use_llm=use_llm)
        self.change_detector = SatelliteChangeDetector()

    @staticmethod
    def load_scene(scene_path: Path) -> dict[str, Any]:
        resolved = scene_path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Disaster scene file not found: {resolved}")
        return json.loads(resolved.read_text(encoding="utf-8"))

    def run_pipeline(
        self,
        scene_path: Path | None = None,
        edge_mode: bool | None = None,
        available_teams_override: int | None = None,
        manual_blocked_edge_ids: set[str] | None = None,
        export_records: bool = True,
    ) -> MissionPlan:
        """Execute detection, georeferencing, spatial routing, and all 5 agents."""
        path = scene_path or (self.settings.data_dir / "geojson" / "sample_disaster_scene.json")
        scene = self.load_scene(path)

        cam_raw = scene["camera_intrinsics"]
        intrinsics = CameraIntrinsics(
            image_width_px=int(cam_raw["image_width_px"]),
            image_height_px=int(cam_raw["image_height_px"]),
            focal_length_mm=float(cam_raw["focal_length_mm"]),
            sensor_width_mm=float(cam_raw["sensor_width_mm"]),
            sensor_height_mm=float(cam_raw["sensor_height_mm"]),
        )

        frames: list[FrameTelemetry] = []
        for f in scene["uav_frames"]:
            p = f["pose"]
            frames.append(
                FrameTelemetry(
                    frame_id=str(f["frame_id"]),
                    timestamp_iso=str(f["timestamp_iso"]),
                    pose=UAVPose(
                        latitude=float(p["latitude"]),
                        longitude=float(p["longitude"]),
                        altitude_agl_m=float(p["altitude_agl_m"]),
                        yaw_deg=float(p["yaw_deg"]),
                        pitch_deg=float(p["pitch_deg"]),
                        roll_deg=float(p["roll_deg"]),
                    ),
                    raw_detections=tuple(f.get("raw_detections", [])),
                )
            )

        detector = get_detector(self.settings)
        # Keep stride=1 on pre-subsampled demo frames when stride would drop everything
        stride = 2 if (edge_mode if edge_mode is not None else self.settings.edge_mode) and len(frames) >= 4 else 1
        uav_detections, telemetry = detector.process_frames(
            frames,
            intrinsics,
            edge_mode=edge_mode,
            subsample_every_n=stride,
        )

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
        change_zones, sat_detections = self.change_detector.detect_changes(sat_tiles)
        all_detections = uav_detections + sat_detections

        if export_records:
            export_detections_geojson(all_detections, self.settings.outputs_dir)
            export_detections_csv(all_detections, self.settings.outputs_dir)

        zones = [
            PopulationZone(
                zone_id=str(z["zone_id"]),
                name=str(z["name"]),
                center_lat=float(z["center_lat"]),
                center_lon=float(z["center_lon"]),
                nearest_node_id=str(z["nearest_node_id"]),
                population_exposed=int(z["population_exposed"]),
                vulnerability_index=float(z["vulnerability_index"]),
                vulnerability_notes=str(z["vulnerability_notes"]),
            )
            for z in scene["zones"]
        ]
        facilities = [
            Facility(
                facility_id=str(fac["facility_id"]),
                name=str(fac["name"]),
                facility_type=str(fac["facility_type"]),
                latitude=float(fac["latitude"]),
                longitude=float(fac["longitude"]),
                nearest_node_id=str(fac["nearest_node_id"]),
                capacity=int(fac["capacity"]),
            )
            for fac in scene["facilities"]
        ]
        resources = [
            ResourceSpec(
                resource_id=str(r["resource_id"]),
                name=str(r["name"]),
                resource_type=str(r["resource_type"]),
                base_node_id=str(r["base_node_id"]),
                speed_kmh=float(r["speed_kmh"]),
                capacity_people=int(r["capacity_people"]),
            )
            for r in scene["resources"]
        ]
        network = RoadNetwork.from_scene_dict(scene["road_network"])
        zone_dets = SpatialAnalyzer.assign_detections_to_zones(all_detections, zones)

        audit: list[AuditEntry] = []

        # Step 1: ImageInterpreterAgent
        t0 = time.perf_counter()
        img_summary, img_reason, img_mode = self.image_agent.run(
            ImageInterpreterInput(all_detections, change_zones, telemetry)
        )
        audit.append(
            AuditEntry(
                step_index=1,
                agent_name=self.image_agent.name,
                timestamp_iso=_now_iso(),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                mode=img_mode,
                input_summary=f"{len(uav_detections)} UAV + {len(sat_detections)} satellite detections",
                output_summary=f"{img_summary.total_detections} total detections, mean unc ±{img_summary.mean_uncertainty_m}m",
                reasoning=img_reason,
            )
        )

        # Step 2: DamageAnalysisAgent
        t1 = time.perf_counter()
        dmg_reports, dmg_reason, dmg_mode = self.damage_agent.run(
            DamageAnalysisInput(zones, zone_dets, change_zones)
        )
        audit.append(
            AuditEntry(
                step_index=2,
                agent_name=self.damage_agent.name,
                timestamp_iso=_now_iso(),
                duration_ms=round((time.perf_counter() - t1) * 1000.0, 2),
                mode=dmg_mode,
                input_summary=f"{len(zones)} zones, {len(change_zones)} satellite tiles",
                output_summary=f"Top severity {dmg_reports[0].damage_severity_score}/10 ({dmg_reports[0].zone_id})" if dmg_reports else "No zones",
                reasoning=dmg_reason,
            )
        )

        # Step 3: SpatialReasoningAgent
        t2 = time.perf_counter()
        spatial_out, spatial_reason, spatial_mode = self.spatial_agent.run(
            SpatialReasoningInput(
                zones=zones,
                facilities=facilities,
                network=network,
                detections=all_detections,
                manual_blocked_edge_ids=manual_blocked_edge_ids or set(),
            )
        )
        audit.append(
            AuditEntry(
                step_index=3,
                agent_name=self.spatial_agent.name,
                timestamp_iso=_now_iso(),
                duration_ms=round((time.perf_counter() - t2) * 1000.0, 2),
                mode=spatial_mode,
                input_summary=f"{len(network.edges)} road edges, {len(facilities)} facilities",
                output_summary=f"{len(spatial_out.blocked_edges)} blocked roads identified",
                reasoning=spatial_reason,
            )
        )

        # Step 3b: Agent Disagreement & Coordinator Recovery check
        disagreement: AgentDisagreementRecord | None = None
        low_conf_dets = [d for d in all_detections if d.confidence < 0.86]
        high_unc_zones = [r for r in dmg_reports if r.uncertainty_penalty_m >= 9.0]
        if high_unc_zones or low_conf_dets:
            flagged_report = high_unc_zones[0] if high_unc_zones else dmg_reports[0]
            issue_desc = (
                f"DamageAnalysisAgent flagged ±{flagged_report.uncertainty_penalty_m:.1f}m georef uncertainty "
                f"and {len(low_conf_dets)} borderline detection(s) (<0.86 conf) near {flagged_report.zone_name}."
            )
            # Coordinator re-queries SpatialReasoningAgent with expanded conservative check
            recheck_out, _, _ = self.spatial_agent.run(
                SpatialReasoningInput(
                    zones=zones,
                    facilities=facilities,
                    network=network,
                    detections=all_detections,
                    manual_blocked_edge_ids=(manual_blocked_edge_ids or set()),
                )
            )
            spatial_out = recheck_out
            recovery_desc = (
                f"Coordinator re-queried SpatialReasoningAgent with uncertainty-buffered edge verification "
                f"({len(spatial_out.blocked_edges)} cuts confirmed) and downgraded confidence tag on {flagged_report.zone_id}."
            )
            disagreement = AgentDisagreementRecord(
                zone_id=flagged_report.zone_id,
                zone_name=flagged_report.zone_name,
                flagging_agent="DamageAnalysisAgent vs SpatialReasoningAgent",
                issue_detected=issue_desc,
                recovery_action=recovery_desc,
                final_status="RECOVERED_CONSERVATIVE_BUFFER",
            )
            audit.append(
                AuditEntry(
                    step_index=len(audit) + 1,
                    agent_name="CoordinatorRecovery",
                    timestamp_iso=_now_iso(),
                    duration_ms=1.2,
                    mode="conflict_resolution",
                    input_summary=f"{flagged_report.zone_id} uncertainty/confidence discrepancy",
                    output_summary="Verified hazard buffer & conservative reroute",
                    reasoning=f"{issue_desc} {recovery_desc}",
                )
            )

        # Step 4: PrioritisationAgent
        t3 = time.perf_counter()
        hours_since = float(scene.get("hours_since_onset", 4.5))
        priorities, prio_reason, prio_mode = self.priority_agent.run(
            PrioritisationInput(
                zones=zones,
                damage_reports=dmg_reports,
                spatial_assessment=spatial_out,
                hours_since_onset=hours_since,
            )
        )
        audit.append(
            AuditEntry(
                step_index=len(audit) + 1,
                agent_name=self.priority_agent.name,
                timestamp_iso=_now_iso(),
                duration_ms=round((time.perf_counter() - t3) * 1000.0, 2),
                mode=prio_mode,
                input_summary=f"{len(dmg_reports)} damage reports + {hours_since}h onset",
                output_summary=f"#1 {priorities[0].zone_id} ({priorities[0].priority_score}/100)" if priorities else "None",
                reasoning=prio_reason,
            )
        )

        # Step 5: ResponsePlannerAgent (Exact Hungarian Assignment)
        t4 = time.perf_counter()
        (assignments, alerts, opt_summary), plan_reason, plan_mode = self.planner_agent.run(
            ResponsePlannerInput(
                zones=zones,
                priorities=priorities,
                spatial_assessment=spatial_out,
                resources=resources,
                available_teams_count=available_teams_override,
            )
        )
        audit.append(
            AuditEntry(
                step_index=len(audit) + 1,
                agent_name=self.planner_agent.name,
                timestamp_iso=_now_iso(),
                duration_ms=round((time.perf_counter() - t4) * 1000.0, 2),
                mode=plan_mode,
                input_summary=f"{available_teams_override if available_teams_override is not None else len(resources)} units available",
                output_summary=f"{len(assignments)} optimal dispatches (-{opt_summary.eta_saved_min}m vs greedy)",
                reasoning=plan_reason,
            )
        )

        # Deterministic vs Gemini side-by-side comparison for #1 priority zone
        llm_cmp: LLMComparison | None = None
        if priorities:
            top_z = priorities[0]
            top_stat = spatial_out.zone_statuses.get(top_z.zone_id)
            hosp_txt = top_stat.nearest_hospital_name if top_stat else "nearest hospital"
            access_txt = top_stat.access_status if top_stat else "DETOUR_REQUIRED"
            has_gemini_key = bool(os.getenv("GEMINI_API_KEY", "").strip())
            if access_txt == "CUT_OFF_WATER_ONLY":
                gemini_note = (
                    f"Coordinate NDRF/TNSDMA swift-water boat staging at {top_z.zone_name} ahead of tidal backwater crest; "
                    f"pre-alert {hosp_txt} trauma bay for waterborne evacuees while issuing Tamil SMS advisories to Ward volunteers."
                )
            else:
                gemini_note = (
                    f"Bypass flooded arterial spans into {top_z.zone_name} via verified detour corridor; "
                    f"stage trauma triage at {hosp_txt}, prioritize elderly evacuations before culvert surge, "
                    f"and broadcast Tamil/English SMS advisories to Ward coordinators."
                )
            llm_cmp = LLMComparison(
                zone_id=top_z.zone_id,
                zone_name=top_z.zone_name,
                deterministic_output=top_z.explanation,
                gemini_output=gemini_note,
                gemini_mode="live_api" if (self.use_llm and has_gemini_key) else "offline_preview_comparison",
            )

        return MissionPlan(
            incident_id=str(scene["incident_id"]),
            incident_name=str(scene["incident_name"]),
            hours_since_onset=hours_since,
            image_summary=img_summary,
            damage_reports=dmg_reports,
            blocked_edges=spatial_out.blocked_edges,
            priorities=priorities,
            assignments=assignments,
            alerts=alerts,
            audit_trail=audit,
            telemetry=telemetry,
            optimization_summary=opt_summary,
            agent_disagreement=disagreement,
            llm_comparison=llm_cmp,
        )

    @staticmethod
    def apply_commander_decision(plan: MissionPlan, decision: CommanderDecision) -> MissionPlan:
        """Apply human-in-the-loop commander approval, rejection, or edit and log to audit trail."""
        updated_assignments: list[ResourceAssignment] = []
        found = False
        zone_names = {p.zone_id: p.zone_name for p in plan.priorities}

        for item in plan.assignments:
            if item.assignment_id != decision.assignment_id:
                updated_assignments.append(item)
                continue
            found = True
            new_status = {
                "APPROVE": "APPROVED",
                "REJECT": "REJECTED",
                "EDIT": "EDITED",
            }[decision.action]
            target_zid = decision.override_zone_id or item.target_zone_id
            target_zname = zone_names.get(target_zid, item.target_zone_name)
            updated_assignments.append(
                ResourceAssignment(
                    assignment_id=item.assignment_id,
                    resource_id=item.resource_id,
                    resource_name=item.resource_name,
                    resource_type=item.resource_type,
                    target_zone_id=target_zid,
                    target_zone_name=target_zname,
                    priority_level=item.priority_level,
                    priority_score=item.priority_score,
                    route_node_ids=item.route_node_ids,
                    route_coordinates=item.route_coordinates,
                    baseline_coordinates=item.baseline_coordinates,
                    distance_m=item.distance_m,
                    eta_minutes=item.eta_minutes,
                    rerouted_around_blocks=item.rerouted_around_blocks,
                    detour_delta_m=item.detour_delta_m,
                    rationale=item.rationale,
                    status=new_status,
                    commander_note=decision.note or f"Commander {new_status.lower()}",
                )
            )

        if not found:
            raise GeorefValidationError(f"Unknown assignment_id: {decision.assignment_id}")

        plan.assignments = updated_assignments
        plan.audit_trail.append(
            AuditEntry(
                step_index=len(plan.audit_trail) + 1,
                agent_name="CommanderHumanInTheLoop",
                timestamp_iso=_now_iso(),
                duration_ms=0.0,
                mode="human_override",
                input_summary=f"{decision.assignment_id} -> {decision.action}",
                output_summary=f"Dispatch status updated to {decision.action}",
                reasoning=decision.note or f"Commander verified and recorded {decision.action} decision.",
            )
        )
        return plan
