import "maplibre-gl/dist/maplibre-gl.css";
import { addProtocol, setWorkerUrl } from "maplibre-gl";
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { Protocol } from "pmtiles";
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import MapLibreGL, {
  Layer,
  Marker,
  NavigationControl,
  Popup,
  ScaleControl,
  Source,
  type MapLayerMouseEvent,
  type MapRef,
  type ViewStateChangeEvent,
} from "react-map-gl/maplibre";
import { WifiOff } from "lucide-react";
import { getBasemapAttribution, getBasemapStyle } from "../map/basemapStyles";
import {
  sanitizePlainText,
  type DetectionPointProperties,
  type LayerFilterMode,
  type RouteViewMode,
} from "../map/geojsonBuilders";
import {
  CHENNAI_CORRIDOR_BOUNDS,
  CHENNAI_DEFAULT_CENTER,
  DEFAULT_MAP_ZOOM,
  MAX_MAP_ZOOM,
  MIN_MAP_ZOOM,
  TAMIL_NADU_MAX_BOUNDS,
  type BasemapMode,
  type MapEnginePreference,
} from "../map/mapConfig";
import type { BlockedEdge, DetectionFeature, ResourceAssignment, ZonePriority } from "../types";
import { MapLayerControls } from "./map/MapLayerControls";
import { MapLegend } from "./map/MapLegend";
import { useMapLayers } from "./map/useMapLayers";

const GoogleMapFallbackLazy = lazy(() => import("./map/GoogleMapFallbackLazy"));

let maplibreConfigured = false;
function ensurePmtilesProtocol() {
  if (maplibreConfigured) return;
  try {
    if (typeof setWorkerUrl === "function" && typeof maplibreWorkerUrl === "string" && maplibreWorkerUrl) {
      setWorkerUrl(maplibreWorkerUrl);
    }
    const protocol = new Protocol();
    addProtocol("pmtiles", protocol.tile);
    maplibreConfigured = true;
  } catch {
    // Safe fallback if running in non-WebGL test env (e.g. jsdom)
  }
}

export interface PopupSelection {
  id: string;
  longitude: number;
  latitude: number;
  title: string;
  classLabel: string;
  confidencePct?: number;
  radiusM?: number;
  timestampIso?: string;
  zoneId?: string;
  zoneName?: string;
  priorityLevel?: string;
  detailLine: string;
}

const OFFLINE_AREA_LABELS = [
  { id: "lbl-adyar-river", lon: 80.2284, lat: 13.0083, text: "Adyar River", kind: "water" as const },
  { id: "lbl-adyar-canal", lon: 80.2316, lat: 13.0102, text: "Adyar Canal", kind: "water" as const },
  { id: "lbl-guindy", lon: 80.2236, lat: 13.0053, text: "GUINDY", kind: "area" as const },
  { id: "lbl-saidapet", lon: 80.2275, lat: 13.0122, text: "SAIDAPET", kind: "area" as const },
  { id: "lbl-velachery", lon: 80.2294, lat: 13.0044, text: "VELACHERY", kind: "area" as const },
  { id: "lbl-taramani", lon: 80.233, lat: 13.006, text: "TARAMANI", kind: "area" as const },
];

export interface OperationalMapProps {
  center: [number, number];
  features: DetectionFeature[];
  assignments: ResourceAssignment[];
  blockedEdges: BlockedEdge[];
  nodes: { node_id: string; name: string; lat: number; lon: number }[];
  edges: { edge_id: string; u: string; v: string; road_name: string; road_type: string }[];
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
  priorities: ZonePriority[];
  layerFilter: LayerFilterMode;
  onLayerFilterChange: (mode: LayerFilterMode) => void;
  highContrast: boolean;
  selectedZoneId: string | null;
  onSelectZone: (zoneId: string) => void;
  selectedDetectionId: string | null;
  onSelectDetection: (detectionId: string | null) => void;
  onExplainZoneClick: (zoneId: string) => void;
}

const DETECTION_BG: Record<string, string> = {
  person: "#dc2626",
  flooded_area: "#0284c7",
  damaged_building: "#d97706",
  vehicle: "#475569",
  building: "#0f766e",
};

const FACILITY_BG: Record<string, string> = {
  hospital: "#0f766e",
  shelter: "#0369a1",
  depot: "#4338ca",
};

function priorityBadgeColors(level: string, highContrast: boolean): string {
  if (highContrast) {
    return "border-yellow-300 bg-black text-yellow-300";
  }
  switch (level) {
    case "CRITICAL":
      return "border-red-800 bg-red-700 text-white";
    case "HIGH":
      return "border-amber-800 bg-amber-700 text-white";
    case "MEDIUM":
      return "border-sky-800 bg-sky-700 text-white";
    default:
      return "border-slate-700 bg-slate-700 text-white";
  }
}

export function OperationalMap({
  center,
  features,
  assignments,
  blockedEdges,
  nodes,
  edges,
  facilities,
  zones,
  priorities,
  layerFilter,
  onLayerFilterChange,
  highContrast,
  selectedZoneId,
  onSelectZone,
  selectedDetectionId,
  onSelectDetection,
  onExplainZoneClick,
}: OperationalMapProps) {
  ensurePmtilesProtocol();

  const mapRef = useRef<MapRef | null>(null);
  const [preferredEngine, setPreferredEngine] = useState<MapEnginePreference>("maplibre");
  const [googleNotice, setGoogleNotice] = useState<string | null>(null);
  const [selectedBasemap, setSelectedBasemap] = useState<BasemapMode>("streets");
  const [routeViewMode, setRouteViewMode] = useState<RouteViewMode>("both");
  const [popupSelection, setPopupSelection] = useState<PopupSelection | null>(null);
  const [mapAnnouncement, setMapAnnouncement] = useState<string>("");
  const [viewState, setViewState] = useState({
    longitude: center[1] ?? CHENNAI_DEFAULT_CENTER[0],
    latitude: center[0] ?? CHENNAI_DEFAULT_CENTER[1],
    zoom: DEFAULT_MAP_ZOOM,
  });

  const prefersReducedMotion = useMemo(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }, []);

  const {
    mapConfig,
    detectionsGeoJSON,
    uncertaintyCirclesGeoJSON,
    facilitiesGeoJSON,
    roadsGeoJSON,
    routesGeoJSON,
    zoneBadgesGeoJSON,
    visibility,
    isOnline,
    tileErrorCount,
    hasTileError,
    effectiveBasemap,
    offlineActive,
    triggerTileError,
    retryOnlineTiles,
  } = useMapLayers({
    features,
    assignments,
    blockedEdges,
    nodes,
    edges,
    facilities,
    zones,
    priorities,
    layerFilter,
    routeViewMode,
    selectedBasemap,
    highContrast,
  });

  const basemapStyle = useMemo(
    () => getBasemapStyle(effectiveBasemap, mapConfig),
    [effectiveBasemap, mapConfig]
  );

  const attribution = useMemo(() => getBasemapAttribution(effectiveBasemap), [effectiveBasemap]);

  // Announce offline fallback transitions automatically in aria-live
  useEffect(() => {
    if (!offlineActive) return;
    if (hasTileError && isOnline) {
      setMapAnnouncement(
        `Offline map active (tile server unavailable). Switched to bundled local vector corridor after ${tileErrorCount} tile errors.`
      );
    } else if (!isOnline) {
      setMapAnnouncement("Offline map active — device offline. Switched to local Tamil Nadu corridor vector map.");
    } else {
      setMapAnnouncement("Offline map active. Switched to local Tamil Nadu corridor vector map.");
    }
  }, [offlineActive, hasTileError, isOnline, tileErrorCount]);

  const panOrFlyTo = useCallback(
    (lon: number, lat: number, nextZoom?: number) => {
      const z = nextZoom ?? viewState.zoom;
      setViewState((prev) => ({ ...prev, longitude: lon, latitude: lat, zoom: z }));
      const inst = mapRef.current?.getMap?.();
      if (inst && typeof inst.easeTo === "function") {
        inst.easeTo({
          center: [lon, lat],
          zoom: z,
          duration: prefersReducedMotion ? 0 : 280,
        });
      }
    },
    [prefersReducedMotion, viewState.zoom]
  );

  // Sync map selection when user picks a detection from the Accessible Table
  useEffect(() => {
    if (!selectedDetectionId) return;
    const match = detectionsGeoJSON.features.find((f) => f.properties.detection_id === selectedDetectionId);
    if (!match) return;
    const p = match.properties;
    setPopupSelection({
      id: p.detection_id,
      longitude: p.longitude,
      latitude: p.latitude,
      title: `${p.class_label} (${p.detection_id})`,
      classLabel: p.class_label,
      confidencePct: p.confidence_pct,
      radiusM: p.confidence_radius_95_m,
      timestampIso: p.timestamp_iso,
      zoneId: p.zone_id,
      zoneName: p.zone_name,
      priorityLevel: p.priority_level,
      detailLine: `Source: ${p.source_type} · Uncertainty tier: ${p.uncertainty_tier}`,
    });
    panOrFlyTo(p.longitude, p.latitude);
  }, [selectedDetectionId, detectionsGeoJSON.features, panOrFlyTo]);

  const handleSelectDetectionFeature = useCallback(
    (p: DetectionPointProperties) => {
      onSelectDetection(p.detection_id);
      if (p.zone_id) onSelectZone(p.zone_id);
      setPopupSelection({
        id: p.detection_id,
        longitude: p.longitude,
        latitude: p.latitude,
        title: `${p.class_label} (${p.detection_id})`,
        classLabel: p.class_label,
        confidencePct: p.confidence_pct,
        radiusM: p.confidence_radius_95_m,
        timestampIso: p.timestamp_iso,
        zoneId: p.zone_id,
        zoneName: p.zone_name,
        priorityLevel: p.priority_level,
        detailLine: `Source: ${p.source_type} · Uncertainty tier: ${p.uncertainty_tier}`,
      });
      setMapAnnouncement(
        `Opened ${p.class_label} ${p.detection_id}, ${p.confidence_pct}% confidence, plus or minus ${p.confidence_radius_95_m.toFixed(1)} metres.`
      );
    },
    [onSelectDetection, onSelectZone]
  );

  const handleEngineChange = (engine: MapEnginePreference) => {
    setPreferredEngine(engine);
    setGoogleNotice(null);
    if (engine === "google" && !isOnline) {
      setPreferredEngine("maplibre");
      setGoogleNotice("No connectivity detected — keeping Offline Vector (MapLibre) active.");
      setMapAnnouncement("Offline detected. Kept MapLibre offline map active.");
      return;
    }
    setMapAnnouncement(
      engine === "google"
        ? "Switched to optional Google Map layer."
        : "Switched to Offline Vector MapLibre basemap."
    );
  };

  const handleBasemapChange = (mode: BasemapMode) => {
    if (mode !== "offline" && hasTileError && isOnline) {
      retryOnlineTiles();
    }
    setSelectedBasemap(mode);
    setMapAnnouncement(`Basemap changed to ${mode}.`);
  };

  const handleLayerFilterChange = (mode: LayerFilterMode) => {
    onLayerFilterChange(mode);
    setMapAnnouncement(`Map layer filter set to ${mode}.`);
  };

  const handleResetCorridor = () => {
    const inst = mapRef.current?.getMap?.();
    if (inst && typeof inst.fitBounds === "function") {
      inst.fitBounds(CHENNAI_CORRIDOR_BOUNDS, {
        padding: 36,
        duration: prefersReducedMotion ? 0 : 300,
      });
    } else {
      panOrFlyTo(CHENNAI_DEFAULT_CENTER[0], CHENNAI_DEFAULT_CENTER[1], DEFAULT_MAP_ZOOM);
    }
    setMapAnnouncement("Map reset to Chennai Adyar-Velachery corridor bounds.");
  };

  const handleMapKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement | null;
    if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;

    const panStep = 0.0009;
    if (e.key === "ArrowUp") {
      e.preventDefault();
      panOrFlyTo(viewState.longitude, Math.min(13.65, viewState.latitude + panStep));
      setMapAnnouncement("Panned map north.");
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      panOrFlyTo(viewState.longitude, Math.max(8.05, viewState.latitude - panStep));
      setMapAnnouncement("Panned map south.");
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      panOrFlyTo(Math.max(76.2, viewState.longitude - panStep), viewState.latitude);
      setMapAnnouncement("Panned map west.");
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      panOrFlyTo(Math.min(80.45, viewState.longitude + panStep), viewState.latitude);
      setMapAnnouncement("Panned map east.");
    } else if (e.key === "+" || e.key === "=") {
      e.preventDefault();
      const nextZ = Math.min(MAX_MAP_ZOOM, viewState.zoom + 1);
      panOrFlyTo(viewState.longitude, viewState.latitude, nextZ);
      setMapAnnouncement(`Zoomed in to level ${nextZ.toFixed(0)}.`);
    } else if (e.key === "-" || e.key === "_") {
      e.preventDefault();
      const nextZ = Math.max(MIN_MAP_ZOOM, viewState.zoom - 1);
      panOrFlyTo(viewState.longitude, viewState.latitude, nextZ);
      setMapAnnouncement(`Zoomed out to level ${nextZ.toFixed(0)}.`);
    } else if (e.key === "Escape") {
      if (popupSelection) {
        e.preventDefault();
        setPopupSelection(null);
        setMapAnnouncement("Closed map feature popup.");
      }
    }
  };

  const handleMapClick = (evt: MapLayerMouseEvent) => {
    const feat = evt.features?.[0];
    if (!feat) return;
    const props = (feat.properties ?? {}) as Record<string, unknown>;

    // Zoom into cluster when clicked
    if (props.cluster) {
      const coords = (feat.geometry as GeoJSON.Point).coordinates;
      panOrFlyTo(coords[0], coords[1], Math.min(MAX_MAP_ZOOM, viewState.zoom + 2));
      setMapAnnouncement(`Expanded cluster of ${String(props.point_count ?? "")} detections.`);
      return;
    }

    if (props.feature_kind === "detection") {
      handleSelectDetectionFeature(props as unknown as DetectionPointProperties);
    } else if (props.feature_kind === "road") {
      setPopupSelection({
        id: sanitizePlainText(props.edge_id),
        longitude: evt.lngLat.lng,
        latitude: evt.lngLat.lat,
        title: `${props.blocked ? "BLOCKED: " : ""}${sanitizePlainText(props.road_name)} (${sanitizePlainText(props.edge_id)})`,
        classLabel: props.blocked ? "Blocked Corridor" : "Open Road",
        detailLine: sanitizePlainText(props.reason),
      });
    } else if (props.feature_kind === "route") {
      const zId = sanitizePlainText(props.target_zone_id);
      if (zId) onSelectZone(zId);
      setPopupSelection({
        id: sanitizePlainText(props.assignment_id),
        longitude: evt.lngLat.lng,
        latitude: evt.lngLat.lat,
        title: `${sanitizePlainText(props.resource_name)} -> ${sanitizePlainText(props.target_zone_name)}`,
        classLabel: props.route_kind === "baseline" ? "Baseline Pre-Disaster Route" : "Hazard-Aware Dispatch Route",
        zoneId: zId,
        zoneName: sanitizePlainText(props.target_zone_name),
        detailLine: `ETA ${Number(props.eta_minutes ?? 0).toFixed(1)} min · ${Number(props.distance_m ?? 0).toFixed(0)} m`,
      });
    }
  };

  const showUnclusteredMarkers = viewState.zoom >= 14.0;

  return (
    <div className="space-y-2.5">
      <div className="sr-only" aria-live="polite">
        {mapAnnouncement}
      </div>

      <MapLayerControls
        preferredEngine={preferredEngine}
        onEngineChange={handleEngineChange}
        basemap={selectedBasemap}
        onBasemapChange={handleBasemapChange}
        layerFilter={layerFilter}
        onLayerFilterChange={handleLayerFilterChange}
        routeViewMode={routeViewMode}
        onRouteViewModeChange={(m) => {
          setRouteViewMode(m);
          setMapAnnouncement(`Route display mode set to ${m}.`);
        }}
        onResetBounds={handleResetCorridor}
        highContrast={highContrast}
      />

      {googleNotice && (
        <div
          role="status"
          className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-950"
        >
          {googleNotice}
        </div>
      )}

      {preferredEngine === "maplibre" && offlineActive && (
        <div
          role="status"
          className={`flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-xs font-semibold ${
            highContrast
              ? "border-yellow-300 bg-black text-yellow-300"
              : "border-amber-400 bg-amber-50 text-amber-950"
          }`}
        >
          <span className="inline-flex items-center gap-2">
            <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              {hasTileError && isOnline
                ? "Offline map active (tile server unavailable) — switched automatically to bundled Adyar–Velachery local vector basemap."
                : !isOnline
                ? "Offline map active (device offline) — rendering bundled Adyar–Velachery local vector basemap."
                : "Offline map active — rendering bundled Adyar–Velachery local vector basemap."}
            </span>
          </span>
          {hasTileError && isOnline && (
            <button
              type="button"
              onClick={() => {
                retryOnlineTiles();
                setSelectedBasemap("streets");
                setMapAnnouncement("Retrying online CARTO Voyager street tiles.");
              }}
              className="cursor-pointer rounded border border-amber-800 px-2.5 py-1 text-xs font-semibold hover:bg-amber-100"
            >
              Retry Online Tiles
            </button>
          )}
        </div>
      )}

      <p id="map-kb-instructions" className={`text-xs ${highContrast ? "text-yellow-300" : "text-slate-600"}`}>
        Keyboard map controls: focus map and use Arrow keys to pan, + / - to zoom, Tab across markers and controls, Enter to open details, Escape to close popups.
      </p>

      {preferredEngine === "google" ? (
        <Suspense
          fallback={
            <div className="flex h-[460px] items-center justify-center rounded-md border border-slate-300 text-xs">
              Loading optional Google Map...
            </div>
          }
        >
          <GoogleMapFallbackLazy
            center={center}
            features={features}
            assignments={assignments}
            blockedEdges={blockedEdges}
            nodes={nodes}
            edges={edges}
            facilities={facilities}
            layerFilter={layerFilter}
            highContrast={highContrast}
            onFailureFallback={() => {
              setPreferredEngine("maplibre");
              setGoogleNotice("Google Maps key unavailable or failed — switched to Offline Vector (MapLibre).");
            }}
          />
        </Suspense>
      ) : (
        <div
          role="application"
          tabIndex={0}
          aria-label="Interactive Tamil Nadu disaster assessment map"
          aria-describedby="map-kb-instructions"
          onKeyDown={handleMapKeyDown}
          className={`relative h-[460px] w-full overflow-hidden rounded-md border focus:outline-none ${
            highContrast ? "border-white" : "border-slate-300"
          }`}
        >
          <MapLibreGL
            ref={mapRef}
            {...viewState}
            onMove={(evt: ViewStateChangeEvent) => setViewState(evt.viewState)}
            onError={(evt) => {
              const sourceId = (evt as unknown as { sourceId?: string })?.sourceId;
              if (
                selectedBasemap !== "offline" &&
                selectedBasemap !== "high-contrast" &&
                sourceId !== "offline-corridor"
              ) {
                triggerTileError();
              }
            }}
            onClick={handleMapClick}
            interactiveLayerIds={[
              "detection-clusters",
              "unclustered-detections",
              "roads-open",
              "roads-blocked",
              "routes-active",
              "routes-baseline",
            ]}
            maxBounds={[
              TAMIL_NADU_MAX_BOUNDS[0][0],
              TAMIL_NADU_MAX_BOUNDS[0][1],
              TAMIL_NADU_MAX_BOUNDS[1][0],
              TAMIL_NADU_MAX_BOUNDS[1][1],
            ]}
            minZoom={MIN_MAP_ZOOM}
            maxZoom={MAX_MAP_ZOOM}
            mapStyle={basemapStyle}
            attributionControl={false}
            style={{ width: "100%", height: "100%" }}
          >
            <NavigationControl position="top-right" showCompass={false} />
            <ScaleControl position="bottom-left" unit="metric" />

            {/* 1. 95% Georef Uncertainty Circles (@turf/circle meter polygons) */}
            {visibility.showCircles && (
              <Source id="uncertainty-circles-src" type="geojson" data={uncertaintyCirclesGeoJSON}>
                <Layer
                  id="uncertainty-circles-fill"
                  type="fill"
                  paint={{
                    "fill-color": [
                      "match",
                      ["get", "class_name"],
                      "flooded_area",
                      "#0284c7",
                      "person",
                      "#dc2626",
                      "damaged_building",
                      "#d97706",
                      "#475569",
                    ],
                    "fill-opacity": highContrast ? 0.28 : 0.16,
                  }}
                />
                <Layer
                  id="uncertainty-circles-outline"
                  type="line"
                  paint={{
                    "line-color": [
                      "match",
                      ["get", "class_name"],
                      "flooded_area",
                      "#0284c7",
                      "person",
                      "#dc2626",
                      "damaged_building",
                      "#d97706",
                      "#475569",
                    ],
                    "line-width": highContrast ? 2 : 1.5,
                  }}
                />
              </Source>
            )}

            {/* 2. Road Network (Plain open vs. Dashed red blocked) */}
            {visibility.showRoads && (
              <Source id="roads-src" type="geojson" data={roadsGeoJSON}>
                <Layer
                  id="roads-open"
                  type="line"
                  filter={["==", ["get", "blocked"], false]}
                  paint={{
                    "line-color": highContrast ? "#e2e8f0" : "#475569",
                    "line-width": highContrast ? 4 : 3,
                    "line-opacity": 0.85,
                  }}
                />
                <Layer
                  id="roads-blocked"
                  type="line"
                  filter={["==", ["get", "blocked"], true]}
                  paint={{
                    "line-color": highContrast ? "#ff4d6d" : "#dc2626",
                    "line-width": 5,
                    "line-dasharray": [2, 1.5],
                  }}
                />
              </Source>
            )}

            {/* 3. Dispatch Routes (Baseline dashed vs. Active solid green/amber detour) */}
            {(visibility.showBaselineRoutes || visibility.showActiveRoutes) && (
              <Source id="routes-src" type="geojson" data={routesGeoJSON}>
                {visibility.showBaselineRoutes && (
                  <Layer
                    id="routes-baseline"
                    type="line"
                    filter={["==", ["get", "route_kind"], "baseline"]}
                    paint={{
                      "line-color": highContrast ? "#f8fafc" : "#64748b",
                      "line-width": 3,
                      "line-dasharray": [2, 1.5],
                      "line-opacity": 0.85,
                    }}
                  />
                )}
                {visibility.showActiveRoutes && (
                  <Layer
                    id="routes-active"
                    type="line"
                    filter={["==", ["get", "route_kind"], "active"]}
                    layout={{ "line-cap": "round", "line-join": "round" }}
                    paint={{
                      "line-color": [
                        "case",
                        ["==", ["get", "rerouted_around_blocks"], true],
                        highContrast ? "#fde047" : "#d97706",
                        highContrast ? "#4ade80" : "#15803d",
                      ],
                      "line-width": highContrast ? 6 : 5,
                      "line-opacity": 0.95,
                    }}
                  />
                )}
              </Source>
            )}

            {/* 4. Clustered Detections Source */}
            {visibility.showDetections && (
              <Source
                id="detections-src"
                type="geojson"
                data={detectionsGeoJSON}
                cluster={true}
                clusterMaxZoom={14}
                clusterRadius={42}
              >
                <Layer
                  id="detection-clusters"
                  type="circle"
                  filter={["has", "point_count"]}
                  paint={{
                    "circle-color": highContrast ? "#facc15" : "#0369a1",
                    "circle-radius": ["step", ["get", "point_count"], 18, 5, 22, 10, 26],
                    "circle-stroke-width": 2,
                    "circle-stroke-color": "#ffffff",
                  }}
                />
                <Layer
                  id="detection-cluster-count"
                  type="symbol"
                  filter={["has", "point_count"]}
                  layout={{
                    "text-field": "{point_count_abbreviated}",
                    "text-size": 12,
                  }}
                  paint={{
                    "text-color": highContrast ? "#000000" : "#ffffff",
                  }}
                />
                <Layer
                  id="unclustered-detections"
                  type="circle"
                  filter={["!", ["has", "point_count"]]}
                  paint={{
                    "circle-color": [
                      "match",
                      ["get", "class_name"],
                      "person",
                      "#dc2626",
                      "flooded_area",
                      "#0284c7",
                      "damaged_building",
                      "#d97706",
                      "#475569",
                    ],
                    "circle-radius": 8,
                    "circle-stroke-width": 2,
                    "circle-stroke-color": "#ffffff",
                  }}
                />
              </Source>
            )}

            {/* 5. Focusable Accessible Marker Buttons (Detections when unclustered, Facilities, Zone Badges) */}
            {visibility.showDetections &&
              showUnclusteredMarkers &&
              detectionsGeoJSON.features.map((feat) => {
                const p = feat.properties;
                const isSelected = selectedDetectionId === p.detection_id;
                const bg = DETECTION_BG[p.class_name] ?? "#475569";
                return (
                  <Marker
                    key={`m-det-${p.detection_id}`}
                    longitude={p.longitude}
                    latitude={p.latitude}
                    anchor="center"
                  >
                    <button
                      type="button"
                      onClick={(ev) => {
                        ev.stopPropagation();
                        handleSelectDetectionFeature(p);
                      }}
                      aria-label={`${p.class_label}, 95% uncertainty ${Math.round(p.confidence_radius_95_m)} metres, priority ${p.priority_level}`}
                      className={`flex h-6 w-6 cursor-pointer items-center justify-center rounded-full border-2 text-[10px] font-extrabold text-white shadow ${
                        isSelected ? "scale-125 ring-4 ring-yellow-300" : "border-white"
                      }`}
                      style={{ backgroundColor: bg }}
                    >
                      {p.symbol_code}
                    </button>
                  </Marker>
                );
              })}

            {visibility.showFacilities &&
              facilitiesGeoJSON.features.map((feat) => {
                const p = feat.properties;
                const bg = FACILITY_BG[p.facility_type] ?? "#0f766e";
                return (
                  <Marker
                    key={`m-fac-${p.facility_id}`}
                    longitude={p.longitude}
                    latitude={p.latitude}
                    anchor="bottom"
                  >
                    <button
                      type="button"
                      onClick={(ev) => {
                        ev.stopPropagation();
                        setPopupSelection({
                          id: p.facility_id,
                          longitude: p.longitude,
                          latitude: p.latitude,
                          title: p.name,
                          classLabel: `${p.facility_type.toUpperCase()} · Cap ${p.capacity}`,
                          detailLine: `Facility ${p.facility_id} · ${p.latitude.toFixed(5)}, ${p.longitude.toFixed(5)}`,
                        });
                      }}
                      aria-label={`${p.name}, ${p.facility_type}, capacity ${p.capacity}`}
                      className="flex cursor-pointer items-center gap-1 rounded border-2 border-white px-1.5 py-0.5 text-[10px] font-bold text-white shadow-md"
                      style={{ backgroundColor: bg }}
                    >
                      <span>[{p.icon_code}]</span>
                      <span className="max-w-[110px] truncate">{p.name.split(" ").slice(0, 2).join(" ")}</span>
                    </button>
                  </Marker>
                );
              })}

            {visibility.showZoneBadges &&
              zoneBadgesGeoJSON.features.map((feat) => {
                const p = feat.properties;
                const [lon, lat] = feat.geometry.coordinates;
                const selected = selectedZoneId === p.zone_id;
                return (
                  <Marker key={`m-zone-${p.zone_id}`} longitude={lon} latitude={lat} anchor="top">
                    <button
                      type="button"
                      onClick={(ev) => {
                        ev.stopPropagation();
                        onSelectZone(p.zone_id);
                        setPopupSelection({
                          id: p.zone_id,
                          longitude: lon,
                          latitude: lat,
                          title: p.zone_name,
                          classLabel: `Priority ${p.priority_level} (${p.priority_score.toFixed(1)}/100)`,
                          zoneId: p.zone_id,
                          zoneName: p.zone_name,
                          priorityLevel: p.priority_level,
                          detailLine: `${p.population_exposed} exposed residents · Rank #${p.rank}`,
                        });
                      }}
                      aria-label={`Zone ${p.zone_name}, priority ${p.priority_level}, score ${p.priority_score.toFixed(1)}`}
                      className={`cursor-pointer rounded border px-1.5 py-0.5 text-[10px] font-extrabold shadow ${priorityBadgeColors(
                        p.priority_level,
                        highContrast
                      )} ${selected ? "ring-2 ring-yellow-300" : ""}`}
                    >
                      {p.badge_text}
                    </button>
                  </Marker>
                );
              })}

            {(effectiveBasemap === "offline" || effectiveBasemap === "high-contrast") &&
              OFFLINE_AREA_LABELS.map((lbl) => (
                <Marker key={lbl.id} longitude={lbl.lon} latitude={lbl.lat} anchor="center">
                  <span
                    aria-hidden="true"
                    className={`pointer-events-none select-none rounded px-1.5 py-0.5 text-[10px] font-bold tracking-wider ${
                      lbl.kind === "water"
                        ? highContrast
                          ? "bg-sky-950/90 text-sky-200 italic"
                          : "bg-sky-100/90 text-sky-900 italic"
                        : highContrast
                        ? "bg-slate-900/80 text-slate-200"
                        : "bg-white/80 text-slate-700"
                    }`}
                  >
                    {lbl.text}
                  </span>
                </Marker>
              ))}

            {/* 6. Sanitized React Popup (no dangerouslySetInnerHTML) */}
            {popupSelection && (
              <Popup
                longitude={popupSelection.longitude}
                latitude={popupSelection.latitude}
                anchor="bottom"
                closeButton={true}
                closeOnClick={false}
                onClose={() => setPopupSelection(null)}
              >
                <div className="max-w-[260px] space-y-1 text-xs text-slate-900">
                  <div className="font-bold">{popupSelection.title}</div>
                  <div className="font-semibold text-slate-700">{popupSelection.classLabel}</div>
                  {typeof popupSelection.confidencePct === "number" && (
                    <div>Confidence: {popupSelection.confidencePct}%</div>
                  )}
                  {typeof popupSelection.radiusM === "number" && (
                    <div>95% Uncertainty: &plusmn;{popupSelection.radiusM.toFixed(1)} m</div>
                  )}
                  <div className="font-mono text-[11px] text-slate-600">
                    {popupSelection.latitude.toFixed(5)}, {popupSelection.longitude.toFixed(5)}
                  </div>
                  {popupSelection.timestampIso && (
                    <div className="font-mono text-[11px] text-slate-600">
                      Time: {popupSelection.timestampIso}
                    </div>
                  )}
                  <div className="text-slate-700">{popupSelection.detailLine}</div>
                  {popupSelection.zoneId && (
                    <button
                      type="button"
                      onClick={() => onExplainZoneClick(popupSelection.zoneId!)}
                      className="mt-1 inline-block cursor-pointer rounded bg-sky-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-sky-800"
                    >
                      Why this zone?
                    </button>
                  )}
                </div>
              </Popup>
            )}
          </MapLibreGL>
        </div>
      )}

      {/* Accessible Non-Canvas Selection Summary & Legend */}
      {popupSelection && (
        <div
          aria-live="polite"
          className={`flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-xs ${
            highContrast ? "border-yellow-300 bg-black text-white" : "border-sky-200 bg-sky-50 text-slate-900"
          }`}
        >
          <div>
            <strong>Selected:</strong> {popupSelection.title} · {popupSelection.classLabel} ·{" "}
            {popupSelection.detailLine}
          </div>
          <div className="flex items-center gap-2">
            {popupSelection.zoneId && (
              <button
                type="button"
                onClick={() => onExplainZoneClick(popupSelection.zoneId!)}
                className="cursor-pointer rounded bg-sky-700 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Why this zone?
              </button>
            )}
            <button
              type="button"
              onClick={() => setPopupSelection(null)}
              className="cursor-pointer rounded border border-slate-400 px-2 py-0.5 text-[11px] font-semibold"
            >
              Close
            </button>
          </div>
        </div>
      )}

      <MapLegend highContrast={highContrast} attribution={attribution} />
    </div>
  );
}
