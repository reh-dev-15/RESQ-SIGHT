"""SpatialReasoningAgent: flags blocked roads, locates nearby facilities, and computes reroutes."""

from __future__ import annotations

from agents.base import BaseAgent
from agents.schemas import SpatialAssessment, SpatialReasoningInput, ZoneSpatialStatus
from geo.routing import DisasterRouter
from geo.spatial_index import SpatialAnalyzer


class SpatialReasoningAgent(BaseAgent[SpatialReasoningInput, SpatialAssessment]):
    """Combines hazard detections with road network topology and critical facility locations."""

    name = "SpatialReasoningAgent"

    def __init__(self, use_llm: bool = False) -> None:
        super().__init__(use_llm=use_llm)
        self.analyzer = SpatialAnalyzer()

    def run_deterministic(
        self, payload: SpatialReasoningInput
    ) -> tuple[SpatialAssessment, str]:
        updated_net, blocked_edges = self.analyzer.apply_hazard_blocks(
            payload.network,
            payload.detections,
            manual_blocked_edge_ids=payload.manual_blocked_edge_ids,
        )
        router = DisasterRouter(updated_net)

        hospitals = [f for f in payload.facilities if f.facility_type == "hospital"]
        depots = [f for f in payload.facilities if f.facility_type == "depot"]
        default_hosp_node = hospitals[0].nearest_node_id if hospitals else "N1"
        default_depot_node = depots[0].nearest_node_id if depots else "N8"

        zone_statuses: dict[str, ZoneSpatialStatus] = {}
        rerouted_count = 0
        isolated_count = 0

        for zone in payload.zones:
            near_h = self.analyzer.find_nearby_facilities(
                zone.center_lat, zone.center_lon, payload.facilities, "hospital", limit=1
            )
            near_s = self.analyzer.find_nearby_facilities(
                zone.center_lat, zone.center_lon, payload.facilities, "shelter", limit=1
            )
            h_fac, h_dist = near_h[0] if near_h else (None, 0.0)
            s_fac, s_dist = near_s[0] if near_s else (None, 0.0)

            depot_cmp = router.compare_route(default_depot_node, zone.nearest_node_id, speed_kmh=34.0)
            hosp_cmp = router.compare_route(
                h_fac.nearest_node_id if h_fac else default_hosp_node,
                zone.nearest_node_id,
                speed_kmh=42.0,
            )

            if depot_cmp.hazard_route is None and hosp_cmp.hazard_route is None:
                access_status = "CUT_OFF_WATER_ONLY"
                isolated_count += 1
            elif depot_cmp.rerouted_around_blocks or hosp_cmp.rerouted_around_blocks:
                access_status = "REROUTED_DETOUR"
                rerouted_count += 1
            else:
                access_status = "PASSABLE"

            inaccess = max(depot_cmp.inaccessibility_factor, hosp_cmp.inaccessibility_factor)
            zone_statuses[zone.zone_id] = ZoneSpatialStatus(
                zone_id=zone.zone_id,
                nearest_hospital_name=h_fac.name if h_fac else "N/A",
                nearest_hospital_dist_m=h_dist,
                nearest_shelter_name=s_fac.name if s_fac else "N/A",
                nearest_shelter_dist_m=s_dist,
                depot_to_zone_route=depot_cmp,
                hospital_to_zone_route=hosp_cmp,
                inaccessibility_factor=round(inaccess, 3),
                access_status=access_status,
            )

        reasoning = (
            f"Flagged {len(blocked_edges)} blocked road segments using hazard detections + 95% "
            f"georeferencing uncertainty buffers. Across {len(payload.zones)} zones: "
            f"{rerouted_count} require hazard detours and {isolated_count} are isolated for road vehicles."
        )
        return (
            SpatialAssessment(
                blocked_edges=blocked_edges,
                zone_statuses=zone_statuses,
                updated_network=updated_net,
            ),
            reasoning,
        )
