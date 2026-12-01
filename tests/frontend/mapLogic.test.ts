import { describe, expect, it } from "vitest";
import {
  buildDetectionsGeoJSON,
  buildFacilitiesGeoJSON,
  buildRoadsGeoJSON,
  buildRoutesGeoJSON,
  buildUncertaintyCirclesGeoJSON,
  buildZoneBadgesGeoJSON,
  getVisibleLayerFlags,
  sanitizePlainText,
} from "../../src/map/geojsonBuilders";
import {
  ALLOWED_TILE_HOSTS,
  DEFAULT_OSM_TILE_TEMPLATE,
  DEFAULT_TILE_ERROR_THRESHOLD,
  getMapConfig,
  hasReachedTileFailureThreshold,
  resolveEffectiveBasemap,
  resolveMapEngineState,
  validateTileUrl,
} from "../../src/map/mapConfig";
import { getBasemapAttribution, getBasemapStyle } from "../../src/map/basemapStyles";
import type { BlockedEdge, DetectionFeature, ResourceAssignment, ZonePriority } from "../../src/types";

function haversineMeters(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

describe("Map Configuration & Security Allow-List", () => {
  it("allows only allow-listed HTTPS CARTO/Esri tile hosts and safe /tiles/ paths", () => {
    expect(DEFAULT_OSM_TILE_TEMPLATE).toBe("https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png");
    expect(ALLOWED_TILE_HOSTS.has("tile.openstreetmap.org")).toBe(false);
    expect(validateTileUrl("https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png", DEFAULT_OSM_TILE_TEMPLATE)).toBe(
      "https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png"
    );
    expect(validateTileUrl("https://tile.openstreetmap.org/{z}/{x}/{y}.png", DEFAULT_OSM_TILE_TEMPLATE)).toBe(
      DEFAULT_OSM_TILE_TEMPLATE
    );
    expect(validateTileUrl("/tiles/chennai.pmtiles", DEFAULT_OSM_TILE_TEMPLATE)).toBe("/tiles/chennai.pmtiles");
    expect(validateTileUrl("https://evil-attacker.example.com/{z}/{x}/{y}.png", DEFAULT_OSM_TILE_TEMPLATE)).toBe(
      DEFAULT_OSM_TILE_TEMPLATE
    );
    expect(validateTileUrl("http://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png", DEFAULT_OSM_TILE_TEMPLATE)).toBe(
      DEFAULT_OSM_TILE_TEMPLATE
    );
    expect(validateTileUrl("/tiles/../../etc/passwd", DEFAULT_OSM_TILE_TEMPLATE)).toBe(DEFAULT_OSM_TILE_TEMPLATE);
  });

  it("defaults to MapLibre and falls back cleanly when Google key is absent or offline", () => {
    expect(resolveMapEngineState("maplibre", "", true).activeEngine).toBe("maplibre");
    const noKey = resolveMapEngineState("google", "", true);
    expect(noKey.activeEngine).toBe("maplibre");
    expect(noKey.googleFallbackNotice).toContain("not configured");

    const offlineGoogle = resolveMapEngineState("google", "AIza-fake-test", false);
    expect(offlineGoogle.activeEngine).toBe("maplibre");
    expect(offlineGoogle.googleFallbackNotice).toContain("offline");

    const validOnlineGoogle = resolveMapEngineState("google", "AIza-fake-test", true);
    expect(validOnlineGoogle.activeEngine).toBe("google");
  });

  it("auto-switches to offline basemap when offline or on tile errors", () => {
    expect(resolveEffectiveBasemap("streets", false, false, false)).toEqual({
      effectiveBasemap: "offline",
      offlineActive: true,
    });
    expect(resolveEffectiveBasemap("satellite", true, true, false)).toEqual({
      effectiveBasemap: "offline",
      offlineActive: true,
    });
    expect(resolveEffectiveBasemap("streets", true, false, true)).toEqual({
      effectiveBasemap: "high-contrast",
      offlineActive: false,
    });
    expect(hasReachedTileFailureThreshold(0)).toBe(false);
    expect(hasReachedTileFailureThreshold(DEFAULT_TILE_ERROR_THRESHOLD - 1)).toBe(false);
    expect(hasReachedTileFailureThreshold(DEFAULT_TILE_ERROR_THRESHOLD)).toBe(true);
  });

  it("produces distinct styles and CARTO/Esri attributions for all 4 basemaps", () => {
    const cfg = getMapConfig({});
    expect(cfg.osmTileTemplate).toBe("https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png");
    expect(getBasemapAttribution("streets")).toBe("© OpenStreetMap contributors © CARTO");
    expect(getBasemapAttribution("satellite")).toContain("Esri");
    expect(getBasemapAttribution("offline")).toContain("Offline");
    expect(getBasemapStyle("streets", cfg).sources["osm-streets"]).toBeDefined();
    expect(getBasemapStyle("satellite", cfg).sources["esri-satellite"]).toBeDefined();
    expect(getBasemapStyle("high-contrast", cfg).sources["offline-corridor"]).toBeDefined();
    expect(getBasemapStyle("offline", cfg).sources["offline-corridor"]).toBeDefined();
  });
});

describe("GeoJSON Builders & Layer Filters", () => {
  const sampleDetections: DetectionFeature[] = [
    {
      type: "Feature",
      id: "DET-1",
      geometry: { type: "Point", coordinates: [80.2285, 13.0085] },
      properties: {
        detection_id: "DET-1",
        frame_id: "FRAME-0015",
        timestamp_iso: "2026-11-30T14:05:12Z",
        class: "flooded_area",
        confidence: 0.94,
        bbox_xyxy: [10, 20, 100, 120],
        confidence_radius_95_m: 15,
        uncertainty_tier: "MODERATE",
        source_type: "uav",
      },
    },
  ];

  const sampleZones = [
    { zone_id: "ZONE-W4", name: "Velachery North Marsh", center_lat: 13.0097, center_lon: 80.2295, population_exposed: 640 },
  ];

  const samplePriorities: ZonePriority[] = [
    {
      rank: 1,
      zone_id: "ZONE-W4",
      zone_name: "Velachery North Marsh",
      priority_score: 94.6,
      priority_level: "CRITICAL",
      priority_icon: "[!]",
      breakdown: {
        damage_severity_term: 0.8,
        people_at_risk_term: 0.9,
        vulnerability_term: 1.3,
        inaccessibility_term: 1.25,
        multiplicative_core_points: 80,
        time_factor_points: 9.6,
        uncertainty_caution_points: 5,
        total_score: 94.6,
      },
      explanation: "Severe flood impact.",
    },
  ];

  it("builds @turf/circle uncertainty polygons with exact ground radius in metres", () => {
    const circles = buildUncertaintyCirclesGeoJSON(sampleDetections, 32);
    expect(circles.features).toHaveLength(1);
    const ring = circles.features[0].geometry.coordinates[0];
    expect(ring.length).toBeGreaterThan(20);
    // Measure distance from center [13.0085, 80.2285] to ring boundary vertices
    for (const [vLon, vLat] of ring.slice(0, 8)) {
      const dist = haversineMeters(13.0085, 80.2285, vLat, vLon);
      expect(dist).toBeGreaterThan(14.5);
      expect(dist).toBeLessThan(15.5);
    }
  });

  it("builds enriched detections, facilities, roads, routes, and zone badges", () => {
    const detGj = buildDetectionsGeoJSON(sampleDetections, sampleZones, samplePriorities);
    expect(detGj.features[0].properties.priority_level).toBe("CRITICAL");
    expect(detGj.features[0].properties.symbol_code).toBe("F");

    const facGj = buildFacilitiesGeoJSON([
      { facility_id: "F1", name: "Guindy Hospital", facility_type: "hospital", latitude: 13.0059, longitude: 80.2251, capacity: 220 },
    ]);
    expect(facGj.features[0].properties.label_text).toBe("[H] Guindy Hospital");

    const roadsGj = buildRoadsGeoJSON(
      [
        { node_id: "N1", name: "Guindy", lat: 13.0059, lon: 80.2251 },
        { node_id: "N2", name: "Saidapet", lat: 13.0075, lon: 80.2274 },
      ],
      [{ edge_id: "E1", u: "N1", v: "N2", road_name: "Anna Salai", road_type: "arterial" }],
      [{ edge_id: "E1", road_name: "Anna Salai", reason: "Flooded", trigger_detection_id: "D1", clearance_distance_m: 2, hazard_buffer_m: 45 } as BlockedEdge]
    );
    expect(roadsGj.features[0].properties.blocked).toBe(true);

    const routesGj = buildRoutesGeoJSON(
      [
        {
          assignment_id: "DISPATCH-01",
          resource_id: "R1",
          resource_name: "Ambulance 1",
          resource_type: "ambulance",
          target_zone_id: "ZONE-W4",
          target_zone_name: "Velachery",
          priority_level: "CRITICAL",
          priority_score: 94.6,
          route_node_ids: ["N1", "N3", "N4"],
          route_coordinates: [
            [13.0059, 80.2251],
            [13.0087, 80.2253],
            [13.0097, 80.2295],
          ],
          baseline_coordinates: [
            [13.0059, 80.2251],
            [13.0097, 80.2295],
          ],
          distance_m: 820,
          eta_minutes: 1.5,
          rerouted_around_blocks: true,
          detour_delta_m: 415,
          rationale: "Rerouted",
          status: "PROPOSED",
          commander_note: "",
        } as ResourceAssignment,
      ],
      "both"
    );
    expect(routesGj.features.map((f) => f.properties.route_kind)).toEqual(["baseline", "active"]);

    const badgesGj = buildZoneBadgesGeoJSON(sampleZones, samplePriorities);
    expect(badgesGj.features[0].properties.badge_text).toBe("[!] CRITICAL (94.6)");
  });

  it("sanitizes unsafe HTML tags from popup strings", () => {
    expect(sanitizePlainText("<script>alert(1)</script>Adyar")).toBe("scriptalert(1)/scriptAdyar");
  });

  it("filters layers deterministically across all filter and route modes", () => {
    expect(getVisibleLayerFlags("detections", "both")).toMatchObject({
      showDetections: true,
      showCircles: true,
      showRoads: false,
      showActiveRoutes: false,
    });
    expect(getVisibleLayerFlags("routes", "detour")).toMatchObject({
      showActiveRoutes: true,
      showBaselineRoutes: false,
      showDetections: false,
    });
    expect(getVisibleLayerFlags("roads", "both")).toMatchObject({
      showRoads: true,
      showFacilities: true,
      showDetections: false,
    });
  });
});
