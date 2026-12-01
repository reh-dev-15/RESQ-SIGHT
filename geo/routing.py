"""Baseline vs. hazard-aware road routing engine with route caching."""

from __future__ import annotations

from dataclasses import dataclass

from geo.network import RoadNetwork


@dataclass(frozen=True)
class RouteResult:
    """Computed path between two network nodes with coordinates and ETA."""

    origin_node_id: str
    destination_node_id: str
    path_node_ids: tuple[str, ...]
    coordinates: tuple[tuple[float, float], ...]
    distance_m: float
    eta_minutes: float
    is_accessible: bool


@dataclass(frozen=True)
class RouteComparison:
    """Before/after disaster route comparison showing detour impact around blocked roads."""

    origin_node_id: str
    destination_node_id: str
    baseline_route: RouteResult | None
    hazard_route: RouteResult | None
    rerouted_around_blocks: bool
    detour_delta_m: float
    inaccessibility_factor: float


class DisasterRouter:
    """Computes and caches baseline and hazard-aware emergency response routes."""

    def __init__(self, network: RoadNetwork) -> None:
        self.network = network
        self._cache: dict[tuple[str, str, frozenset[str], float], RouteComparison] = {}

    def _to_route_result(
        self,
        origin: str,
        dest: str,
        path_info: tuple[list[str], float] | None,
        speed_kmh: float,
    ) -> RouteResult | None:
        if path_info is None:
            return None
        node_ids, dist_m = path_info
        coords = tuple(
            (self.network.nodes[nid].lat, self.network.nodes[nid].lon)
            for nid in node_ids
        )
        speed_mps = max(1.0, (speed_kmh * 1000.0) / 3600.0)
        eta_min = (dist_m / speed_mps) / 60.0
        return RouteResult(
            origin_node_id=origin,
            destination_node_id=dest,
            path_node_ids=tuple(node_ids),
            coordinates=coords,
            distance_m=round(dist_m, 1),
            eta_minutes=round(eta_min, 2),
            is_accessible=True,
        )

    def compare_route(
        self,
        origin_node_id: str,
        destination_node_id: str,
        speed_kmh: float = 35.0,
    ) -> RouteComparison:
        """Compute baseline (pre-disaster) vs. hazard-aware route around blocked roads."""
        blocked_key = self.network.blocked_edge_ids()
        cache_key = (origin_node_id, destination_node_id, blocked_key, round(speed_kmh, 2))
        if cache_key in self._cache:
            return self._cache[cache_key]

        base_raw = self.network.shortest_path(origin_node_id, destination_node_id, ignore_blocks=True)
        hazard_raw = self.network.shortest_path(origin_node_id, destination_node_id, ignore_blocks=False)

        baseline_route = self._to_route_result(origin_node_id, destination_node_id, base_raw, speed_kmh)
        hazard_route = self._to_route_result(origin_node_id, destination_node_id, hazard_raw, speed_kmh)

        if baseline_route is None:
            comp = RouteComparison(
                origin_node_id=origin_node_id,
                destination_node_id=destination_node_id,
                baseline_route=None,
                hazard_route=None,
                rerouted_around_blocks=False,
                detour_delta_m=0.0,
                inaccessibility_factor=1.0,
            )
            self._cache[cache_key] = comp
            return comp

        if hazard_route is None:
            # Completely cut off by blocked roads -> maximum inaccessibility (boats/airlift needed)
            comp = RouteComparison(
                origin_node_id=origin_node_id,
                destination_node_id=destination_node_id,
                baseline_route=baseline_route,
                hazard_route=None,
                rerouted_around_blocks=True,
                detour_delta_m=float("inf"),
                inaccessibility_factor=1.0,
            )
            self._cache[cache_key] = comp
            return comp

        detour = max(0.0, round(hazard_route.distance_m - baseline_route.distance_m, 1))
        rerouted = hazard_route.path_node_ids != baseline_route.path_node_ids
        base_dist = max(1.0, baseline_route.distance_m)
        detour_ratio = detour / base_dist
        # Normalized inaccessibility in [0.25, 1.45] for priority scoring
        inaccessibility = min(1.45, 0.35 + detour_ratio * 0.85 + (0.15 if rerouted else 0.0))

        comp = RouteComparison(
            origin_node_id=origin_node_id,
            destination_node_id=destination_node_id,
            baseline_route=baseline_route,
            hazard_route=hazard_route,
            rerouted_around_blocks=rerouted,
            detour_delta_m=detour,
            inaccessibility_factor=round(inaccessibility, 3),
        )
        self._cache[cache_key] = comp
        return comp
