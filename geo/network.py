"""Road network graph representation with NetworkX integration and pure-Python fallback."""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Any

from georef.camera_model import GeorefValidationError
from georef.raycaster import haversine_distance_m

try:
    import networkx as nx  # type: ignore[import-not-found]
    _HAS_NETWORKX = True
except ImportError:
    nx = None
    _HAS_NETWORKX = False


@dataclass(frozen=True)
class RoadNode:
    """Intersection or waypoint node in the road graph."""

    node_id: str
    name: str
    lat: float
    lon: float

    def __post_init__(self) -> None:
        if not (-90.0 <= self.lat <= 90.0) or not (-180.0 <= self.lon <= 180.0):
            raise GeorefValidationError(f"Invalid RoadNode coordinates for {self.node_id}")


@dataclass
class RoadEdge:
    """Undirected road segment connecting two RoadNodes."""

    edge_id: str
    u: str
    v: str
    road_name: str
    road_type: str
    length_m: float
    is_blocked: bool = False
    block_reason: str = ""
    hazard_uncertainty_m: float = 0.0


@dataclass
class RoadNetwork:
    """Topological road graph supporting dynamic road blocking and shortest paths."""

    nodes: dict[str, RoadNode] = field(default_factory=dict)
    edges: dict[str, RoadEdge] = field(default_factory=dict)
    _adj: dict[str, list[tuple[str, str]]] = field(default_factory=dict)

    @classmethod
    def from_scene_dict(cls, network_data: dict[str, Any]) -> RoadNetwork:
        """Construct a RoadNetwork from bundled GeoJSON/JSON scene data."""
        net = cls()
        for raw_n in network_data.get("nodes", []):
            node = RoadNode(
                node_id=str(raw_n["node_id"]),
                name=str(raw_n["name"]),
                lat=float(raw_n["lat"]),
                lon=float(raw_n["lon"]),
            )
            net.add_node(node)

        for raw_e in network_data.get("edges", []):
            u = str(raw_e["u"])
            v = str(raw_e["v"])
            if u not in net.nodes or v not in net.nodes:
                raise GeorefValidationError(f"Edge {raw_e.get('edge_id')} references missing node")
            nu, nv = net.nodes[u], net.nodes[v]
            length_m = float(raw_e.get("length_m") or haversine_distance_m(nu.lat, nu.lon, nv.lat, nv.lon))
            net.add_edge(
                RoadEdge(
                    edge_id=str(raw_e["edge_id"]),
                    u=u,
                    v=v,
                    road_name=str(raw_e.get("road_name", "Unnamed Road")),
                    road_type=str(raw_e.get("road_type", "secondary")),
                    length_m=round(length_m, 2),
                )
            )
        return net

    def add_node(self, node: RoadNode) -> None:
        self.nodes[node.node_id] = node
        self._adj.setdefault(node.node_id, [])

    def add_edge(self, edge: RoadEdge) -> None:
        self.edges[edge.edge_id] = edge
        self._adj.setdefault(edge.u, []).append((edge.v, edge.edge_id))
        self._adj.setdefault(edge.v, []).append((edge.u, edge.edge_id))

    def clone_unblocked(self) -> RoadNetwork:
        """Create a fresh shallow copy of topology with all blocks cleared."""
        copy_net = RoadNetwork(nodes=dict(self.nodes))
        for eid, edge in self.edges.items():
            copy_net.add_edge(
                RoadEdge(
                    edge_id=eid,
                    u=edge.u,
                    v=edge.v,
                    road_name=edge.road_name,
                    road_type=edge.road_type,
                    length_m=edge.length_m,
                    is_blocked=False,
                    block_reason="",
                    hazard_uncertainty_m=0.0,
                )
            )
        return copy_net

    def mark_edge_blocked(self, edge_id: str, reason: str, uncertainty_m: float = 0.0) -> None:
        if edge_id in self.edges:
            self.edges[edge_id].is_blocked = True
            self.edges[edge_id].block_reason = reason
            self.edges[edge_id].hazard_uncertainty_m = round(uncertainty_m, 2)

    def blocked_edge_ids(self) -> frozenset[str]:
        return frozenset(eid for eid, e in self.edges.items() if e.is_blocked)

    def shortest_path(
        self,
        source_node_id: str,
        target_node_id: str,
        ignore_blocks: bool = False,
    ) -> tuple[list[str], float] | None:
        """Compute shortest path (node_ids, total_distance_m) using NetworkX or Dijkstra."""
        if source_node_id not in self.nodes or target_node_id not in self.nodes:
            return None
        if source_node_id == target_node_id:
            return [source_node_id], 0.0

        if _HAS_NETWORKX and nx is not None:
            graph = nx.Graph()
            for nid in self.nodes:
                graph.add_node(nid)
            for edge in self.edges.values():
                if ignore_blocks or not edge.is_blocked:
                    graph.add_edge(edge.u, edge.v, weight=edge.length_m)
            try:
                path = nx.shortest_path(graph, source=source_node_id, target=target_node_id, weight="weight")
                dist = nx.path_weight(graph, path, weight="weight")
                return list(path), float(dist)
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                return None

        # Pure-Python Dijkstra fallback
        distances: dict[str, float] = {source_node_id: 0.0}
        prev: dict[str, str] = {}
        heap: list[tuple[float, str]] = [(0.0, source_node_id)]
        visited: set[str] = set()

        while heap:
            cur_dist, u = heapq.heappop(heap)
            if u in visited:
                continue
            visited.add(u)
            if u == target_node_id:
                path: list[str] = []
                node = target_node_id
                while node in prev or node == source_node_id:
                    path.append(node)
                    if node == source_node_id:
                        break
                    node = prev[node]
                path.reverse()
                return path, round(cur_dist, 2)

            for v, edge_id in self._adj.get(u, []):
                edge = self.edges[edge_id]
                if not ignore_blocks and edge.is_blocked:
                    continue
                alt = cur_dist + edge.length_m
                if alt < distances.get(v, float("inf")):
                    distances[v] = alt
                    prev[v] = u
                    heapq.heappush(heap, (alt, v))
        return None
