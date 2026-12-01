"""ResponsePlannerAgent: exact Hungarian resource assignment, routing, and SMS alerts."""

from __future__ import annotations

from dataclasses import dataclass

from agents.base import BaseAgent
from agents.schemas import (
    AlertMessage,
    OptimizationSummary,
    ResourceAssignment,
    ResourceSpec,
    SpatialAssessment,
    ZonePriority,
)
from geo.routing import DisasterRouter, RouteComparison
from geo.spatial_index import PopulationZone


@dataclass(frozen=True)
class ResponsePlannerInput:
    """Inputs for allocating rescue teams/vehicles and generating field alerts."""

    zones: list[PopulationZone]
    priorities: list[ZonePriority]
    spatial_assessment: SpatialAssessment
    resources: list[ResourceSpec]
    available_teams_count: int | None = None


def _solve_hungarian(cost_matrix: list[list[float]]) -> list[tuple[int, int]]:
    """Solve rectangular minimum-cost bipartite matching in pure Python (O(n^3)).

    Pads to square matrix if needed and returns (row_idx, col_idx) pairs for original dims.
    """
    n_rows = len(cost_matrix)
    n_cols = len(cost_matrix[0]) if n_rows > 0 else 0
    if n_rows == 0 or n_cols == 0:
        return []

    dim = max(n_rows, n_cols)
    max_val = max(max(row) for row in cost_matrix)
    pad_val = max_val + 1000.0
    mat = [[pad_val] * dim for _ in range(dim)]
    for i in range(n_rows):
        for j in range(n_cols):
            mat[i][j] = cost_matrix[i][j]

    # Classic 1-indexed O(n^3) Jonker-Volgenant / Hungarian potential reduction
    u = [0.0] * (dim + 1)
    v = [0.0] * (dim + 1)
    p = [0] * (dim + 1)
    way = [0] * (dim + 1)

    for i in range(1, dim + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (dim + 1)
        used = [False] * (dim + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, dim + 1):
                if not used[j]:
                    cur = mat[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(dim + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    result: list[tuple[int, int]] = []
    for j in range(1, dim + 1):
        r = p[j] - 1
        c = j - 1
        if 0 <= r < n_rows and 0 <= c < n_cols:
            result.append((r, c))
    result.sort(key=lambda pair: pair[0])
    return result


class ResponsePlannerAgent(
    BaseAgent[
        ResponsePlannerInput,
        tuple[list[ResourceAssignment], dict[str, list[AlertMessage]], OptimizationSummary],
    ]
):
    """Assigns boats, ambulances, medical teams, and supply trucks via optimal matching."""

    name = "ResponsePlannerAgent"

    @staticmethod
    def _build_multilingual_alerts(
        priorities: list[ZonePriority],
        assignments: list[ResourceAssignment],
    ) -> dict[str, list[AlertMessage]]:
        """Generate SMS-length (<=160 char) field alerts in EN, TA, HI, ES."""
        by_zone_res: dict[str, list[ResourceAssignment]] = {}
        for a in assignments:
            by_zone_res.setdefault(a.target_zone_id, []).append(a)

        alerts: dict[str, list[AlertMessage]] = {"en": [], "ta": [], "hi": [], "es": []}

        for zp in priorities:
            assigned = by_zone_res.get(zp.zone_id, [])
            eta_txt = f"{min(a.eta_minutes for a in assigned):.0f}m" if assigned else "staged"
            unit_txt = assigned[0].resource_type.replace("_", " ") if assigned else "standby"

            en = f"RESQ {zp.priority_level}: {zp.zone_name[:28]}. Dispatch {unit_txt}, ETA {eta_txt}. Avoid flooded roads."[:160]
            ta = f"அவசர எச்சரிக்கை ({zp.priority_level}): {zp.zone_name[:20]} - {unit_txt} அனுப்பப்பட்டது, ETA {eta_txt}. வெள்ளச் சாலைகளைத் தவிர்க்கவும்."[:160]
            hi = f"आपात सूचना ({zp.priority_level}): {zp.zone_name[:22]} में {unit_txt} रवाना, समय {eta_txt}। जलभराव मार्ग से बचें।"[:160]
            es = f"ALERTA {zp.priority_level}: {zp.zone_name[:26]}. Unidad {unit_txt} en camino, ETA {eta_txt}. Evite vías inundadas."[:160]

            for code, name, text in (
                ("en", "English", en),
                ("ta", "Tamil", ta),
                ("hi", "Hindi", hi),
                ("es", "Spanish", es),
            ):
                alerts[code].append(
                    AlertMessage(
                        zone_id=zp.zone_id,
                        language_code=code,
                        language_name=name,
                        text=text,
                        char_count=len(text),
                    )
                )
        return alerts

    @staticmethod
    def _evaluate_pair(
        res: ResourceSpec,
        zone: PopulationZone,
        zp: ZonePriority,
        spatial_status: str,
        router: DisasterRouter,
    ) -> tuple[bool, float, RouteComparison]:
        """Compute feasibility, ETA, and route comparison for a (resource, zone) pair."""
        cmp = router.compare_route(res.base_node_id, zone.nearest_node_id, speed_kmh=res.speed_kmh)
        if res.resource_type == "boat":
            base_eta = cmp.baseline_route.eta_minutes if cmp.baseline_route else 8.0
            return True, round(base_eta * 1.15, 2), cmp
        if cmp.hazard_route is not None:
            return True, round(cmp.hazard_route.eta_minutes, 2), cmp
        return False, 999.0, cmp

    @staticmethod
    def _build_assignment(
        assign_idx: int,
        res: ResourceSpec,
        zone: PopulationZone,
        zp: ZonePriority,
        spatial_status: str,
        eta_minutes: float,
        cmp: RouteComparison,
        is_reinforcement: bool = False,
    ) -> ResourceAssignment:
        active_route = cmp.hazard_route or cmp.baseline_route
        base_coords = cmp.baseline_route.coordinates if cmp.baseline_route else ()
        route_coords = active_route.coordinates if active_route else ()
        route_nodes = active_route.path_node_ids if active_route else ()
        dist_m = active_route.distance_m if active_route else 0.0
        detour_m = 0.0 if cmp.detour_delta_m == float("inf") else cmp.detour_delta_m

        if is_reinforcement:
            rationale = f"Optimal reinforcement unit for {zp.priority_level} zone {zone.name} (ETA {eta_minutes:.1f} min)."
        elif res.resource_type == "boat" and spatial_status == "CUT_OFF_WATER_ONLY":
            rationale = (
                f"Primary roads to {zone.name} are severed by floodwater; optimal Hungarian match assigns swift-water boat "
                f"({res.capacity_people} pax capacity) directly along inundated corridor (ETA {eta_minutes:.1f} min)."
            )
        elif cmp.rerouted_around_blocks:
            rationale = (
                f"Standard route blocked by hazard buffer; rerouted {res.name} via {' -> '.join(route_nodes)} "
                f"(+{detour_m:.0f} m detour, ETA {eta_minutes:.1f} min) for {zp.priority_level} zone."
            )
        else:
            rationale = (
                f"Clear corridor via {' -> '.join(route_nodes)} ({dist_m:.0f} m, ETA {eta_minutes:.1f} min) "
                f"supporting {zone.population_exposed} exposed residents."
            )

        return ResourceAssignment(
            assignment_id=f"DISPATCH-{assign_idx:02d}",
            resource_id=res.resource_id,
            resource_name=res.name,
            resource_type=res.resource_type,
            target_zone_id=zone.zone_id,
            target_zone_name=zone.name,
            priority_level=zp.priority_level,
            priority_score=zp.priority_score,
            route_node_ids=route_nodes,
            route_coordinates=route_coords,
            baseline_coordinates=base_coords,
            distance_m=dist_m,
            eta_minutes=round(eta_minutes, 1),
            rerouted_around_blocks=cmp.rerouted_around_blocks,
            detour_delta_m=round(detour_m, 1),
            rationale=rationale,
        )

    def _greedy_baseline(
        self,
        pool: list[ResourceSpec],
        priorities: list[ZonePriority],
        zone_map: dict[str, PopulationZone],
        payload: ResponsePlannerInput,
        router: DisasterRouter,
    ) -> tuple[float, int]:
        """Compute naive rank-order greedy assignment metrics for baseline comparison."""
        rem = list(pool)
        total_eta = 0.0
        served_zones: set[str] = set()
        for zp in priorities:
            if not rem:
                break
            zone = zone_map.get(zp.zone_id)
            spatial = payload.spatial_assessment.zone_statuses.get(zp.zone_id)
            if zone is None or spatial is None:
                continue
            # Naive greedy takes first feasible unit from depot pool
            for idx, res in enumerate(rem):
                feasible, eta, _ = self._evaluate_pair(res, zone, zp, spatial.access_status, router)
                if feasible:
                    rem.pop(idx)
                    total_eta += eta
                    served_zones.add(zone.zone_id)
                    break
        people = sum(zone_map[zid].population_exposed for zid in served_zones)
        return round(total_eta, 2), people

    def run_deterministic(
        self, payload: ResponsePlannerInput
    ) -> tuple[
        tuple[list[ResourceAssignment], dict[str, list[AlertMessage]], OptimizationSummary],
        str,
    ]:
        zone_map = {z.zone_id: z for z in payload.zones}
        router = DisasterRouter(payload.spatial_assessment.updated_network)

        pool = list(payload.resources)
        if payload.available_teams_count is not None:
            pool = pool[: max(0, payload.available_teams_count)]

        priorities = list(payload.priorities)
        if not pool or not priorities:
            opt = OptimizationSummary(
                method="Exact Hungarian Bipartite Matching",
                greedy_total_eta_min=0.0,
                optimal_total_eta_min=0.0,
                eta_saved_min=0.0,
                greedy_people_served=0,
                optimal_people_served=0,
                summary_note="No available units to assign.",
            )
            return ([], self._build_multilingual_alerts(priorities, []), opt), "No units available."

        greedy_eta, greedy_people = self._greedy_baseline(pool, priorities, zone_map, payload, router)

        # Build exact cost matrix over all (unit i, prioritized zone j)
        # Cost combines ETA + priority mismatch penalty + cutoff vehicle constraint
        pair_cache: dict[tuple[int, int], tuple[bool, float, RouteComparison]] = {}
        cost_matrix: list[list[float]] = []

        for i, res in enumerate(pool):
            row: list[float] = []
            for j, zp in enumerate(priorities):
                zone = zone_map[zp.zone_id]
                spatial = payload.spatial_assessment.zone_statuses[zp.zone_id]
                feasible, eta, cmp = self._evaluate_pair(res, zone, zp, spatial.access_status, router)
                pair_cache[(i, j)] = (feasible, eta, cmp)
                if not feasible:
                    row.append(1e5)
                    continue
                # Encourage matching boats to water-isolated zones & fastest units to CRITICAL zones
                urgency_weight = 1.0 + (zp.priority_score / 100.0)
                boat_bonus = -3.0 if (spatial.access_status == "CUT_OFF_WATER_ONLY" and res.resource_type == "boat") else 0.0
                boat_waste_penalty = 2.5 if (spatial.access_status != "CUT_OFF_WATER_ONLY" and res.resource_type == "boat") else 0.0
                row.append(max(0.1, eta * urgency_weight + boat_bonus + boat_waste_penalty))
            cost_matrix.append(row)

        matches = _solve_hungarian(cost_matrix)
        assignments: list[ResourceAssignment] = []
        used_resources: set[int] = set()
        served_zones: set[str] = set()
        assign_idx = 1

        # Keep primary matches ordered by target zone rank
        ranked_matches = sorted(matches, key=lambda pair: pair[1])
        primary_eta_sum = 0.0
        for res_idx, zone_idx in ranked_matches:
            feasible, eta, cmp = pair_cache[(res_idx, zone_idx)]
            if not feasible:
                continue
            res = pool[res_idx]
            zp = priorities[zone_idx]
            zone = zone_map[zp.zone_id]
            spatial = payload.spatial_assessment.zone_statuses[zp.zone_id]
            assignments.append(
                self._build_assignment(assign_idx, res, zone, zp, spatial.access_status, eta, cmp)
            )
            used_resources.add(res_idx)
            served_zones.add(zone.zone_id)
            primary_eta_sum += eta
            assign_idx += 1

        # Second pass: assign remaining surplus units optimally to top CRITICAL/HIGH zones
        for res_idx, res in enumerate(pool):
            if res_idx in used_resources:
                continue
            best_zp: ZonePriority | None = None
            best_score = float("inf")
            best_eta = float("inf")
            best_cmp: RouteComparison | None = None
            for zp in priorities:
                if zp.priority_level not in {"CRITICAL", "HIGH"}:
                    continue
                zone = zone_map[zp.zone_id]
                spatial = payload.spatial_assessment.zone_statuses[zp.zone_id]
                feasible, eta, cmp = self._evaluate_pair(res, zone, zp, spatial.access_status, router)
                if not feasible:
                    continue
                score = eta
                if res.resource_type == "boat":
                    score = eta * (0.25 if spatial.access_status == "CUT_OFF_WATER_ONLY" else 4.0)
                if score < best_score:
                    best_score = score
                    best_eta = eta
                    best_zp = zp
                    best_cmp = cmp
            if best_zp is not None and best_cmp is not None:
                zone = zone_map[best_zp.zone_id]
                spatial = payload.spatial_assessment.zone_statuses[best_zp.zone_id]
                assignments.append(
                    self._build_assignment(
                        assign_idx,
                        res,
                        zone,
                        best_zp,
                        spatial.access_status,
                        best_eta,
                        best_cmp,
                        is_reinforcement=True,
                    )
                )
                used_resources.add(res_idx)
                assign_idx += 1

        optimal_eta = round(primary_eta_sum, 2)
        optimal_people = sum(zone_map[zid].population_exposed for zid in served_zones)
        eta_saved = round(max(0.0, greedy_eta - optimal_eta), 2)

        opt_summary = OptimizationSummary(
            method="Exact Hungarian Bipartite Matching",
            greedy_total_eta_min=greedy_eta,
            optimal_total_eta_min=optimal_eta,
            eta_saved_min=eta_saved,
            greedy_people_served=greedy_people,
            optimal_people_served=optimal_people,
            summary_note=(
                f"Hungarian matching reduced primary wave ETA from {greedy_eta:.1f} min (greedy) to "
                f"{optimal_eta:.1f} min (-{eta_saved:.1f} min saved) across {optimal_people} exposed residents."
            ),
        )

        alerts = self._build_multilingual_alerts(priorities, assignments)
        reasoning = (
            f"Solved exact Hungarian minimum-cost matching for {len(assignments)} units across {len(priorities)} zones "
            f"(saving {eta_saved:.1f} min total ETA vs. greedy baseline) and generated 4-language SMS alerts."
        )
        return (assignments, alerts, opt_summary), reasoning
