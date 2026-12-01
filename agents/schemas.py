"""Strict input/output schemas for every ResQ-Sight disaster assessment agent."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from detection.change_detection import ChangeDetectionZone
from detection.detector import DetectionRecord, InferenceTelemetry
from geo.network import RoadNetwork
from geo.routing import RouteComparison
from geo.spatial_index import BlockedEdgeAssessment, Facility, PopulationZone
from georef.camera_model import GeorefValidationError


@dataclass(frozen=True)
class ImageInterpreterInput:
    """Input payload for ImageInterpreterAgent."""

    detections: list[DetectionRecord]
    change_zones: list[ChangeDetectionZone]
    telemetry: InferenceTelemetry


@dataclass(frozen=True)
class ImageSummary:
    """Validated summary produced by ImageInterpreterAgent."""

    total_detections: int
    class_counts: dict[str, int]
    mean_confidence: float
    mean_uncertainty_m: float
    max_uncertainty_m: float
    satellite_change_count: int
    narrative_summary: str
    mode: str = "deterministic"


@dataclass(frozen=True)
class DamageAnalysisInput:
    """Input payload for DamageAnalysisAgent."""

    zones: list[PopulationZone]
    zone_detections: dict[str, list[DetectionRecord]]
    change_zones: list[ChangeDetectionZone]


@dataclass(frozen=True)
class ZoneDamageReport:
    """Per-zone structural and flood damage assessment."""

    zone_id: str
    zone_name: str
    damage_severity_score: float  # 0.0 - 10.0
    normalized_severity: float    # 0.1 - 1.0
    damaged_buildings: int
    flooded_detections: int
    people_detected: int
    vehicles_detected: int
    satellite_severity: float
    uncertainty_penalty_m: float
    severity_label: str


@dataclass(frozen=True)
class SpatialReasoningInput:
    """Input payload for SpatialReasoningAgent."""

    zones: list[PopulationZone]
    facilities: list[Facility]
    network: RoadNetwork
    detections: list[DetectionRecord]
    manual_blocked_edge_ids: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class ZoneSpatialStatus:
    """Proximity, blocked-road, and rerouting status for a single zone."""

    zone_id: str
    nearest_hospital_name: str
    nearest_hospital_dist_m: float
    nearest_shelter_name: str
    nearest_shelter_dist_m: float
    depot_to_zone_route: RouteComparison
    hospital_to_zone_route: RouteComparison
    inaccessibility_factor: float
    access_status: str


@dataclass(frozen=True)
class SpatialAssessment:
    """Output produced by SpatialReasoningAgent."""

    blocked_edges: list[BlockedEdgeAssessment]
    zone_statuses: dict[str, ZoneSpatialStatus]
    updated_network: RoadNetwork


@dataclass(frozen=True)
class PriorityTermBreakdown:
    """Transparent per-factor breakdown for the 'Why this zone?' explainability panel."""

    damage_severity_term: float
    people_at_risk_term: float
    vulnerability_term: float
    inaccessibility_term: float
    multiplicative_core_points: float
    time_factor_points: float
    uncertainty_caution_points: float
    total_score: float


@dataclass(frozen=True)
class ZonePriority:
    """Ranked priority score and human-readable reasoning for a disaster zone."""

    rank: int
    zone_id: str
    zone_name: str
    priority_score: float
    priority_level: str  # CRITICAL | HIGH | MODERATE | LOW
    priority_icon: str
    breakdown: PriorityTermBreakdown
    explanation: str


@dataclass(frozen=True)
class ResourceSpec:
    """Available emergency response unit."""

    resource_id: str
    name: str
    resource_type: str
    base_node_id: str
    speed_kmh: float
    capacity_people: int


@dataclass(frozen=True)
class ResourceAssignment:
    """Assigned dispatch recommendation with route, ETA, and commander approval state."""

    assignment_id: str
    resource_id: str
    resource_name: str
    resource_type: str
    target_zone_id: str
    target_zone_name: str
    priority_level: str
    priority_score: float
    route_node_ids: tuple[str, ...]
    route_coordinates: tuple[tuple[float, float], ...]
    baseline_coordinates: tuple[tuple[float, float], ...]
    distance_m: float
    eta_minutes: float
    rerouted_around_blocks: bool
    detour_delta_m: float
    rationale: str
    status: str = "PENDING"  # PENDING | APPROVED | REJECTED | EDITED
    commander_note: str = ""


@dataclass(frozen=True)
class AlertMessage:
    """SMS-length multilingual field alert for emergency responders and residents."""

    zone_id: str
    language_code: str
    language_name: str
    text: str
    char_count: int


@dataclass(frozen=True)
class AuditEntry:
    """Immutable audit-trail entry recording an agent step or commander override."""

    step_index: int
    agent_name: str
    timestamp_iso: str
    duration_ms: float
    mode: str
    input_summary: str
    output_summary: str
    reasoning: str


@dataclass
class CommanderDecision:
    """Human-in-the-loop commander approval, rejection, or edit payload."""

    assignment_id: str
    action: str  # APPROVE | REJECT | EDIT
    note: str = ""
    override_zone_id: str | None = None

    def __post_init__(self) -> None:
        self.action = self.action.strip().upper()
        if self.action not in {"APPROVE", "REJECT", "EDIT"}:
            raise GeorefValidationError(f"Invalid commander action: {self.action}")
        if len(self.note) > 300:
            raise GeorefValidationError("Commander note exceeds 300 characters")


@dataclass(frozen=True)
class OptimizationSummary:
    """Comparison of exact Hungarian bipartite matching against greedy dispatch baseline."""

    method: str
    greedy_total_eta_min: float
    optimal_total_eta_min: float
    eta_saved_min: float
    greedy_people_served: int
    optimal_people_served: int
    summary_note: str


@dataclass(frozen=True)
class AgentDisagreementRecord:
    """Captures inter-agent uncertainty/confidence conflict and coordinator recovery."""

    zone_id: str
    zone_name: str
    flagging_agent: str
    issue_detected: str
    recovery_action: str
    final_status: str


@dataclass(frozen=True)
class LLMComparison:
    """Side-by-side comparison of deterministic engine vs. Gemini enrichment for #1 zone."""

    zone_id: str
    zone_name: str
    deterministic_output: str
    gemini_output: str
    gemini_mode: str


@dataclass
class MissionPlan:
    """Complete multi-agent disaster assessment and response plan."""

    incident_id: str
    incident_name: str
    hours_since_onset: float
    image_summary: ImageSummary
    damage_reports: list[ZoneDamageReport]
    blocked_edges: list[BlockedEdgeAssessment]
    priorities: list[ZonePriority]
    assignments: list[ResourceAssignment]
    alerts: dict[str, list[AlertMessage]]
    audit_trail: list[AuditEntry]
    telemetry: InferenceTelemetry
    optimization_summary: OptimizationSummary | None = None
    agent_disagreement: AgentDisagreementRecord | None = None
    llm_comparison: LLMComparison | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize MissionPlan cleanly for FastAPI / JSON responses."""
        return {
            "incident_id": self.incident_id,
            "incident_name": self.incident_name,
            "hours_since_onset": self.hours_since_onset,
            "image_summary": asdict(self.image_summary),
            "damage_reports": [asdict(r) for r in self.damage_reports],
            "blocked_edges": [asdict(b) for b in self.blocked_edges],
            "priorities": [asdict(p) for p in self.priorities],
            "assignments": [asdict(a) for a in self.assignments],
            "alerts": {
                lang: [asdict(m) for m in msgs] for lang, msgs in self.alerts.items()
            },
            "audit_trail": [asdict(e) for e in self.audit_trail],
            "telemetry": asdict(self.telemetry),
            "optimization_summary": asdict(self.optimization_summary) if self.optimization_summary else None,
            "agent_disagreement": asdict(self.agent_disagreement) if self.agent_disagreement else None,
            "llm_comparison": asdict(self.llm_comparison) if self.llm_comparison else None,
        }
