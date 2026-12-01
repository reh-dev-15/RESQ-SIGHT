import circle from "@turf/circle";
import type { Feature, FeatureCollection, LineString, Point, Polygon } from "geojson";
import type { BlockedEdge, DetectionFeature, ResourceAssignment, ZonePriority } from "../types";

export type LayerFilterMode = "all" | "detections" | "routes" | "roads";
export type RouteViewMode = "both" | "detour" | "baseline";

export interface DetectionPointProperties {
  feature_kind: "detection";
  detection_id: string;
  frame_id: string;
  class_name: string;
  class_label: string;
  symbol_code: string;
  confidence: number;
  confidence_pct: number;
  confidence_radius_95_m: number;
  uncertainty_tier: string;
  timestamp_iso: string;
  source_type: string;
  latitude: number;
  longitude: number;
  zone_id: string;
  zone_name: string;
  priority_level: string;
  priority_score: number;
}

export interface UncertaintyCircleProperties {
  feature_kind: "uncertainty_circle";
  detection_id: string;
  class_name: string;
  radius_m: number;
  uncertainty_tier: string;
}

export interface FacilityProperties {
  feature_kind: "facility";
  facility_id: string;
  name: string;
  facility_type: string;
  capacity: number;
  icon_code: string;
  label_text: string;
  latitude: number;
  longitude: number;
}

export interface RoadSegmentProperties {
  feature_kind: "road";
  edge_id: string;
  road_name: string;
  road_type: string;
  blocked: boolean;
  reason: string;
  from_name: string;
  to_name: string;
}

export interface RouteLineProperties {
  feature_kind: "route";
  assignment_id: string;
  resource_name: string;
  resource_type: string;
  target_zone_id: string;
  target_zone_name: string;
  route_kind: "baseline" | "active";
  rerouted_around_blocks: boolean;
  detour_delta_m: number;
  eta_minutes: number;
  distance_m: number;
  status: string;
}

export interface ZoneBadgeProperties {
  feature_kind: "zone_badge";
  zone_id: string;
  zone_name: string;
  rank: number;
  priority_level: string;
  priority_icon: string;
  priority_score: number;
  population_exposed: number;
  badge_text: string;
}

export function sanitizePlainText(input: unknown, fallback = ""): string {
  if (typeof input !== "string") return fallback;
  return input.replace(/[\u0000-\u001F\u007F<>]/g, "").trim() || fallback;
}

const CLASS_SYMBOLS: Record<string, { code: string; label: string }> = {
  person: { code: "P", label: "Person" },
  vehicle: { code: "V", label: "Vehicle" },
  building: { code: "H", label: "Building" },
  damaged_building: { code: "B", label: "Damaged Building" },
  flooded_area: { code: "F", label: "Flood Zone" },
};

const FACILITY_CODES: Record<string, string> = {
  hospital: "H",
  shelter: "S",
  depot: "D",
};

function haversineApproxM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const meanLat = (((lat1 + lat2) / 2) * Math.PI) / 180;
  const x = dLon * Math.cos(meanLat);
  return 6371000 * Math.hypot(dLat, x);
}

export function buildDetectionsGeoJSON(
  features: DetectionFeature[],
  zones: { zone_id: string; name: string; center_lat: number; center_lon: number }[],
  priorities: ZonePriority[]
): FeatureCollection<Point, DetectionPointProperties> {
  const prioByZone = new Map<string, ZonePriority>();
  for (const p of priorities) {
    prioByZone.set(p.zone_id, p);
  }

  const mapped: Feature<Point, DetectionPointProperties>[] = features.map((feat) => {
    const [lon, lat] = feat.geometry.coordinates;
    const p = feat.properties;
    let nearestZone = zones[0];
    let bestDist = Infinity;
    for (const z of zones) {
      const d = haversineApproxM(lat, lon, z.center_lat, z.center_lon);
      if (d < bestDist) {
        bestDist = d;
        nearestZone = z;
      }
    }
    const prio = nearestZone ? prioByZone.get(nearestZone.zone_id) : undefined;
    const meta = CLASS_SYMBOLS[p.class] ?? { code: "D", label: p.class.replace("_", " ") };

    return {
      type: "Feature",
      id: p.detection_id,
      geometry: {
        type: "Point",
        coordinates: [lon, lat],
      },
      properties: {
        feature_kind: "detection",
        detection_id: sanitizePlainText(p.detection_id),
        frame_id: sanitizePlainText(p.frame_id),
        class_name: sanitizePlainText(p.class),
        class_label: meta.label,
        symbol_code: meta.code,
        confidence: Number(p.confidence),
        confidence_pct: Math.round(Number(p.confidence) * 100),
        confidence_radius_95_m: Number(p.confidence_radius_95_m),
        uncertainty_tier: sanitizePlainText(p.uncertainty_tier),
        timestamp_iso: sanitizePlainText(p.timestamp_iso),
        source_type: sanitizePlainText(p.source_type),
        latitude: lat,
        longitude: lon,
        zone_id: nearestZone ? sanitizePlainText(nearestZone.zone_id) : "",
        zone_name: nearestZone ? sanitizePlainText(nearestZone.name) : "",
        priority_level: prio ? sanitizePlainText(prio.priority_level) : "MEDIUM",
        priority_score: prio ? prio.priority_score : 0,
      },
    };
  });

  return { type: "FeatureCollection", features: mapped };
}

export function buildUncertaintyCirclesGeoJSON(
  features: DetectionFeature[],
  steps = 48
): FeatureCollection<Polygon, UncertaintyCircleProperties> {
  const polygons: Feature<Polygon, UncertaintyCircleProperties>[] = features.map((feat) => {
    const [lon, lat] = feat.geometry.coordinates;
    const p = feat.properties;
    const radiusM = Math.max(1, Number(p.confidence_radius_95_m) || 1);
    const poly = circle([lon, lat], radiusM / 1000, {
      steps,
      units: "kilometers",
      properties: {
        feature_kind: "uncertainty_circle" as const,
        detection_id: sanitizePlainText(p.detection_id),
        class_name: sanitizePlainText(p.class),
        radius_m: radiusM,
        uncertainty_tier: sanitizePlainText(p.uncertainty_tier),
      },
    });
    return poly as Feature<Polygon, UncertaintyCircleProperties>;
  });

  return { type: "FeatureCollection", features: polygons };
}

export function buildFacilitiesGeoJSON(
  facilities: {
    facility_id: string;
    name: string;
    facility_type: string;
    latitude: number;
    longitude: number;
    capacity: number;
  }[]
): FeatureCollection<Point, FacilityProperties> {
  return {
    type: "FeatureCollection",
    features: facilities.map((fac) => {
      const code = FACILITY_CODES[fac.facility_type] ?? "F";
      const cleanName = sanitizePlainText(fac.name);
      return {
        type: "Feature",
        id: fac.facility_id,
        geometry: {
          type: "Point",
          coordinates: [fac.longitude, fac.latitude],
        },
        properties: {
          feature_kind: "facility",
          facility_id: sanitizePlainText(fac.facility_id),
          name: cleanName,
          facility_type: sanitizePlainText(fac.facility_type),
          capacity: fac.capacity,
          icon_code: code,
          label_text: `[${code}] ${cleanName}`,
          latitude: fac.latitude,
          longitude: fac.longitude,
        },
      };
    }),
  };
}

export function buildRoadsGeoJSON(
  nodes: { node_id: string; name: string; lat: number; lon: number }[],
  edges: { edge_id: string; u: string; v: string; road_name: string; road_type: string }[],
  blockedEdges: BlockedEdge[]
): FeatureCollection<LineString, RoadSegmentProperties> {
  const nodeMap = new Map(nodes.map((n) => [n.node_id, n]));
  const blockedMap = new Map(blockedEdges.map((b) => [b.edge_id, b]));

  const lines: Feature<LineString, RoadSegmentProperties>[] = [];
  for (const edge of edges) {
    const nu = nodeMap.get(edge.u);
    const nv = nodeMap.get(edge.v);
    if (!nu || !nv) continue;
    const block = blockedMap.get(edge.edge_id);
    lines.push({
      type: "Feature",
      id: edge.edge_id,
      geometry: {
        type: "LineString",
        coordinates: [
          [nu.lon, nu.lat],
          [nv.lon, nv.lat],
        ],
      },
      properties: {
        feature_kind: "road",
        edge_id: sanitizePlainText(edge.edge_id),
        road_name: sanitizePlainText(edge.road_name),
        road_type: sanitizePlainText(edge.road_type),
        blocked: Boolean(block),
        reason: block ? sanitizePlainText(block.reason) : "Passable corridor",
        from_name: sanitizePlainText(nu.name),
        to_name: sanitizePlainText(nv.name),
      },
    });
  }

  return { type: "FeatureCollection", features: lines };
}

export function buildRoutesGeoJSON(
  assignments: ResourceAssignment[],
  routeViewMode: RouteViewMode = "both"
): FeatureCollection<LineString, RouteLineProperties> {
  const lines: Feature<LineString, RouteLineProperties>[] = [];

  for (const a of assignments) {
    if ((routeViewMode === "both" || routeViewMode === "baseline") && a.baseline_coordinates?.length > 1) {
      lines.push({
        type: "Feature",
        id: `${a.assignment_id}-base`,
        geometry: {
          type: "LineString",
          coordinates: a.baseline_coordinates.map(([lat, lon]) => [lon, lat]),
        },
        properties: {
          feature_kind: "route",
          assignment_id: sanitizePlainText(a.assignment_id),
          resource_name: sanitizePlainText(a.resource_name),
          resource_type: sanitizePlainText(a.resource_type),
          target_zone_id: sanitizePlainText(a.target_zone_id),
          target_zone_name: sanitizePlainText(a.target_zone_name),
          route_kind: "baseline",
          rerouted_around_blocks: a.rerouted_around_blocks,
          detour_delta_m: a.detour_delta_m,
          eta_minutes: a.eta_minutes,
          distance_m: a.distance_m,
          status: sanitizePlainText(a.status),
        },
      });
    }

    if ((routeViewMode === "both" || routeViewMode === "detour") && a.route_coordinates?.length > 1) {
      lines.push({
        type: "Feature",
        id: `${a.assignment_id}-active`,
        geometry: {
          type: "LineString",
          coordinates: a.route_coordinates.map(([lat, lon]) => [lon, lat]),
        },
        properties: {
          feature_kind: "route",
          assignment_id: sanitizePlainText(a.assignment_id),
          resource_name: sanitizePlainText(a.resource_name),
          resource_type: sanitizePlainText(a.resource_type),
          target_zone_id: sanitizePlainText(a.target_zone_id),
          target_zone_name: sanitizePlainText(a.target_zone_name),
          route_kind: "active",
          rerouted_around_blocks: a.rerouted_around_blocks,
          detour_delta_m: a.detour_delta_m,
          eta_minutes: a.eta_minutes,
          distance_m: a.distance_m,
          status: sanitizePlainText(a.status),
        },
      });
    }
  }

  return { type: "FeatureCollection", features: lines };
}

export function buildZoneBadgesGeoJSON(
  zones: { zone_id: string; name: string; center_lat: number; center_lon: number; population_exposed: number }[],
  priorities: ZonePriority[]
): FeatureCollection<Point, ZoneBadgeProperties> {
  const prioMap = new Map(priorities.map((p) => [p.zone_id, p]));
  const points: Feature<Point, ZoneBadgeProperties>[] = zones.map((z) => {
    const p = prioMap.get(z.zone_id);
    const level = sanitizePlainText(p?.priority_level ?? "LOW");
    const icon = sanitizePlainText(p?.priority_icon ?? "[-]");
    const score = p?.priority_score ?? 0;
    return {
      type: "Feature",
      id: z.zone_id,
      geometry: {
        type: "Point",
        coordinates: [z.center_lon, z.center_lat],
      },
      properties: {
        feature_kind: "zone_badge",
        zone_id: sanitizePlainText(z.zone_id),
        zone_name: sanitizePlainText(z.name),
        rank: p?.rank ?? 99,
        priority_level: level,
        priority_icon: icon,
        priority_score: score,
        population_exposed: z.population_exposed,
        badge_text: `${icon} ${level} (${score.toFixed(1)})`,
      },
    };
  });

  return { type: "FeatureCollection", features: points };
}

export interface VisibleLayerFlags {
  showDetections: boolean;
  showCircles: boolean;
  showFacilities: boolean;
  showRoads: boolean;
  showActiveRoutes: boolean;
  showBaselineRoutes: boolean;
  showZoneBadges: boolean;
}

export function getVisibleLayerFlags(
  layerFilter: LayerFilterMode,
  routeViewMode: RouteViewMode = "both"
): VisibleLayerFlags {
  const showRoutes = layerFilter === "all" || layerFilter === "routes";
  return {
    showDetections: layerFilter === "all" || layerFilter === "detections",
    showCircles: layerFilter === "all" || layerFilter === "detections",
    showFacilities: layerFilter === "all" || layerFilter === "roads",
    showRoads: layerFilter === "all" || layerFilter === "roads",
    showActiveRoutes: showRoutes && (routeViewMode === "both" || routeViewMode === "detour"),
    showBaselineRoutes: showRoutes && (routeViewMode === "both" || routeViewMode === "baseline"),
    showZoneBadges: layerFilter === "all" || layerFilter === "detections",
  };
}
