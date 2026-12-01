"""Spatial indexing, facility proximity, and uncertainty-aware hazard road blocking."""

from __future__ import annotations

import math
from dataclasses import dataclass

from detection.detector import DetectionRecord
from geo.network import RoadEdge, RoadNetwork
from georef.raycaster import haversine_distance_m, wgs84_to_enu_offset

try:
    from shapely.geometry import LineString, Point  # type: ignore[import-not-found]
    _HAS_SHAPELY = True
except ImportError:
    LineString = None
    Point = None
    _HAS_SHAPELY = False


@dataclass(frozen=True)
class Facility:
    """Critical response facility (hospital, cyclone shelter, or supply depot)."""

    facility_id: str
    name: str
    facility_type: str
    latitude: float
    longitude: float
    nearest_node_id: str
    capacity: int


@dataclass(frozen=True)
class PopulationZone:
    """Assessment sector with exposed population and structural vulnerability."""

    zone_id: str
    name: str
    center_lat: float
    center_lon: float
    nearest_node_id: str
    population_exposed: int
    vulnerability_index: float
    vulnerability_notes: str


@dataclass(frozen=True)
class BlockedEdgeAssessment:
    """Audit record explaining why a road segment was flagged blocked."""

    edge_id: str
    road_name: str
    reason: str
    trigger_detection_id: str
    clearance_distance_m: float
    hazard_buffer_m: float


def point_to_segment_distance_m(
    p_lat: float,
    p_lon: float,
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
) -> float:
    """Compute shortest ground distance (meters) from point P to segment AB."""
    if _HAS_SHAPELY and Point is not None and LineString is not None:
        # Local ENU projection at segment midpoint for meter-accurate Shapely distance
        mid_lat = 0.5 * (a_lat + b_lat)
        mid_lon = 0.5 * (a_lon + b_lon)
        px, py = wgs84_to_enu_offset(mid_lat, mid_lon, p_lat, p_lon)
        ax, ay = wgs84_to_enu_offset(mid_lat, mid_lon, a_lat, a_lon)
        bx, by = wgs84_to_enu_offset(mid_lat, mid_lon, b_lat, b_lon)
        return float(Point(px, py).distance(LineString([(ax, ay), (bx, by)])))

    mid_lat = 0.5 * (a_lat + b_lat)
    mid_lon = 0.5 * (a_lon + b_lon)
    px, py = wgs84_to_enu_offset(mid_lat, mid_lon, p_lat, p_lon)
    ax, ay = wgs84_to_enu_offset(mid_lat, mid_lon, a_lat, a_lon)
    bx, by = wgs84_to_enu_offset(mid_lat, mid_lon, b_lat, b_lon)

    abx, aby = bx - ax, by - ay
    ab_len2 = abx * abx + aby * aby
    if ab_len2 <= 1e-9:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / ab_len2))
    proj_x = ax + t * abx
    proj_y = ay + t * aby
    return math.hypot(px - proj_x, py - proj_y)


class SpatialAnalyzer:
    """Performs uncertainty-aware road blockage detection and facility proximity queries."""

    def __init__(
        self,
        base_flood_block_radius_m: float = 42.0,
        base_debris_block_radius_m: float = 24.0,
    ) -> None:
        self.base_flood_block_radius_m = base_flood_block_radius_m
        self.base_debris_block_radius_m = base_debris_block_radius_m

    def find_nearby_facilities(
        self,
        lat: float,
        lon: float,
        facilities: list[Facility],
        facility_type: str | None = None,
        limit: int = 3,
    ) -> list[tuple[Facility, float]]:
        """Return nearest facilities sorted by straight-line distance in meters."""
        filtered = [
            f for f in facilities if facility_type is None or f.facility_type == facility_type
        ]
        scored = [
            (f, round(haversine_distance_m(lat, lon, f.latitude, f.longitude), 1))
            for f in filtered
        ]
        scored.sort(key=lambda item: item[1])
        return scored[:limit]

    def apply_hazard_blocks(
        self,
        network: RoadNetwork,
        detections: list[DetectionRecord],
        manual_blocked_edge_ids: set[str] | None = None,
    ) -> tuple[RoadNetwork, list[BlockedEdgeAssessment]]:
        """Remove roads intersected by flood/debris hazards + georef uncertainty buffers."""
        working = network.clone_unblocked()
        assessments: list[BlockedEdgeAssessment] = []
        blocked_seen: set[str] = set()

        hazard_detections = [
            d for d in detections if d.class_name in {"flooded_area", "damaged_building"}
        ]

        for edge_id, edge in working.edges.items():
            if manual_blocked_edge_ids and edge_id in manual_blocked_edge_ids:
                reason = "Commander / What-If simulated road closure"
                working.mark_edge_blocked(edge_id, reason, uncertainty_m=0.0)
                blocked_seen.add(edge_id)
                assessments.append(
                    BlockedEdgeAssessment(
                        edge_id=edge_id,
                        road_name=edge.road_name,
                        reason=reason,
                        trigger_detection_id="MANUAL-SIM",
                        clearance_distance_m=0.0,
                        hazard_buffer_m=0.0,
                    )
                )
                continue

            nu = working.nodes[edge.u]
            nv = working.nodes[edge.v]
            for det in hazard_detections:
                base_r = (
                    self.base_flood_block_radius_m
                    if det.class_name == "flooded_area"
                    else self.base_debris_block_radius_m
                )
                # Differentiator A: propagate georeferencing 95% uncertainty into road hazard buffer
                effective_buffer = base_r + det.confidence_radius_95_m
                dist_m = point_to_segment_distance_m(
                    det.latitude, det.longitude, nu.lat, nu.lon, nv.lat, nv.lon
                )
                if dist_m <= effective_buffer and edge_id not in blocked_seen:
                    reason = (
                        f"{det.class_name.replace('_', ' ').title()} ({det.detection_id}) "
                        f"within {dist_m:.1f}m <= {effective_buffer:.1f}m uncertainty buffer"
                    )
                    working.mark_edge_blocked(
                        edge_id, reason, uncertainty_m=det.confidence_radius_95_m
                    )
                    blocked_seen.add(edge_id)
                    assessments.append(
                        BlockedEdgeAssessment(
                            edge_id=edge_id,
                            road_name=edge.road_name,
                            reason=reason,
                            trigger_detection_id=det.detection_id,
                            clearance_distance_m=round(dist_m, 2),
                            hazard_buffer_m=round(effective_buffer, 2),
                        )
                    )
                    break

        return working, assessments

    @staticmethod
    def assign_detections_to_zones(
        detections: list[DetectionRecord],
        zones: list[PopulationZone],
    ) -> dict[str, list[DetectionRecord]]:
        """Group each detection into its closest assessment zone."""
        grouped: dict[str, list[DetectionRecord]] = {z.zone_id: [] for z in zones}
        if not zones:
            return grouped
        for det in detections:
            best_zone = min(
                zones,
                key=lambda z: haversine_distance_m(det.latitude, det.longitude, z.center_lat, z.center_lon),
            )
            grouped[best_zone.zone_id].append(det)
        return grouped
