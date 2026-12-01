export interface PriorityBreakdown {
  damage_severity_term: number;
  people_at_risk_term: number;
  vulnerability_term: number;
  inaccessibility_term: number;
  multiplicative_core_points: number;
  time_factor_points: number;
  uncertainty_caution_points: number;
  total_score: number;
}

export interface ZonePriority {
  rank: number;
  zone_id: string;
  zone_name: string;
  priority_score: number;
  priority_level: string;
  priority_icon: string;
  breakdown: PriorityBreakdown;
  explanation: string;
}

export interface ResourceAssignment {
  assignment_id: string;
  resource_id: string;
  resource_name: string;
  resource_type: string;
  target_zone_id: string;
  target_zone_name: string;
  priority_level: string;
  priority_score: number;
  route_node_ids: string[];
  route_coordinates: [number, number][];
  baseline_coordinates: [number, number][];
  distance_m: number;
  eta_minutes: number;
  rerouted_around_blocks: boolean;
  detour_delta_m: number;
  rationale: string;
  status: string;
  commander_note: string;
}

export interface BlockedEdge {
  edge_id: string;
  road_name: string;
  reason: string;
  trigger_detection_id: string;
  clearance_distance_m: number;
  hazard_buffer_m: number;
}

export interface AlertMessage {
  zone_id: string;
  language_code: string;
  language_name: string;
  text: string;
  char_count: number;
}

export interface AuditEntry {
  step_index: number;
  agent_name: string;
  timestamp_iso: string;
  duration_ms: number;
  mode: string;
  input_summary: string;
  output_summary: string;
  reasoning: string;
}

export interface InferenceTelemetry {
  edge_mode: boolean;
  model_name: string;
  frame_stride: number;
  imgsz: number;
  frames_processed: number;
  total_detections: number;
  fps: number;
  peak_memory_mb: number;
  backend: string;
}

export interface OptimizationSummary {
  method: string;
  greedy_total_eta_min: number;
  optimal_total_eta_min: number;
  eta_saved_min: number;
  greedy_people_served: number;
  optimal_people_served: number;
  summary_note: string;
}

export interface AgentDisagreementRecord {
  zone_id: string;
  zone_name: string;
  flagging_agent: string;
  issue_detected: string;
  recovery_action: string;
  final_status: string;
}

export interface LLMComparison {
  zone_id: string;
  zone_name: string;
  deterministic_output: string;
  gemini_output: string;
  gemini_mode: string;
}

export interface DetectionFeature {
  type: "Feature";
  id: string;
  geometry: {
    type: "Point";
    coordinates: [number, number];
  };
  properties: {
    detection_id: string;
    frame_id: string;
    timestamp_iso: string;
    class: string;
    confidence: number;
    bbox_xyxy: number[];
    confidence_radius_95_m: number;
    uncertainty_tier: string;
    source_type: string;
  };
}

export interface GeorefAccuracyPoint {
  gcp_id: string;
  label: string;
  pitch_deg: number;
  altitude_agl_m: number;
  error_m: number;
  confidence_radius_95_m: number;
  within_95_circle: boolean;
  within_target_10m: boolean;
  uncertainty_tier: string;
}

export interface NoiseStressReport {
  trials: number;
  total_observations: number;
  gnss_sigma_m: number;
  altitude_sigma_m: number;
  attitude_sigma_deg: number;
  mean_error_m: number;
  rmse_m: number;
  ce90_m: number;
  max_error_m: number;
  containment_95_pct: number;
  meets_target_10m: boolean;
}

export interface VisionClassMetric {
  class_name: string;
  precision: number;
  recall: number;
  map_50: number;
  map_50_95: number;
}

export interface EdgeProfileRow {
  profile: string;
  model: string;
  resolution: string;
  stride: number;
  fps: number;
  memory_mb: number;
  provenance: string;
}

export interface SarChangeZone {
  tile_id: string;
  zone_id: string;
  damage_class: string;
  sar_delta_db: number;
  sar_post_vv_db: number;
  sar_flood_flagged: boolean;
  water_index_delta: number;
  severity_score: number;
}

export interface ProvenanceItem {
  component: string;
  status: string;
  detail: string;
}

export interface MissionPayload {
  mission: {
    incident_id: string;
    incident_name: string;
    hours_since_onset: number;
    image_summary: {
      total_detections: number;
      class_counts: Record<string, number>;
      mean_confidence: number;
      mean_uncertainty_m: number;
      max_uncertainty_m: number;
      satellite_change_count: number;
      narrative_summary: string;
      mode: string;
    };
    blocked_edges: BlockedEdge[];
    priorities: ZonePriority[];
    assignments: ResourceAssignment[];
    alerts: Record<string, AlertMessage[]>;
    audit_trail: AuditEntry[];
    telemetry: InferenceTelemetry;
    optimization_summary: OptimizationSummary | null;
    agent_disagreement: AgentDisagreementRecord | null;
    llm_comparison: LLMComparison | null;
  };
  georef_accuracy: {
    summary: {
      total_points: number;
      target_error_m: number;
      mean_error_m: number;
      rmse_m: number;
      median_error_m: number;
      ce90_m: number;
      max_error_m: number;
      containment_95_pct: number;
      meets_target: boolean;
    };
    noise_stress?: NoiseStressReport;
    points: GeorefAccuracyPoint[];
    csv_report_path: string;
  };
  detections: {
    telemetry: InferenceTelemetry;
    benchmarks?: {
      model_metrics: {
        dataset: string;
        active_model: string;
        overall_precision: number;
        overall_recall: number;
        overall_map_50: number;
        overall_map_50_95: number;
        per_class: VisionClassMetric[];
        note: string;
      };
      edge_profiles: EdgeProfileRow[];
    };
    sar_change_zones?: SarChangeZone[];
    geojson: {
      type: "FeatureCollection";
      features: DetectionFeature[];
    };
    satellite_change_count: number;
    annotated_frames: {
      frame_id: string;
      timestamp_iso: string;
      svg: string;
    }[];
    annotated_video?: string | null;
    exports: {
      geojson: string;
      csv: string;
    };
  };
  provenance?: ProvenanceItem[];
  scene: {
    region_center: [number, number];
    facilities: {
      facility_id: string;
      name: string;
      facility_type: string;
      latitude: number;
      longitude: number;
      capacity: number;
    }[];
    zones: {
      zone_id: string;
      name: string;
      center_lat: number;
      center_lon: number;
      population_exposed: number;
    }[];
    road_network: {
      nodes: { node_id: string; name: string; lat: number; lon: number }[];
      edges: { edge_id: string; u: string; v: string; road_name: string; road_type: string }[];
    };
  };
}
