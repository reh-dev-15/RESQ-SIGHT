/// <reference types="google.maps" />
import { useCallback, useMemo, useState } from "react";
import {
  APILoadingStatus,
  APIProvider,
  AdvancedMarker,
  Circle,
  CollisionBehavior,
  ColorScheme,
  InfoWindow,
  Map as GoogleMap,
  Pin,
  Polyline,
  useAdvancedMarkerRef,
  useApiLoadingStatus,
} from "@vis.gl/react-google-maps";
import type { BlockedEdge, DetectionFeature, ResourceAssignment } from "../../types";
import type { LayerFilterMode } from "../../map/geojsonBuilders";

interface GoogleMapFallbackLazyProps {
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
  layerFilter: LayerFilterMode;
  highContrast: boolean;
  onFailureFallback: () => void;
}

interface SelectedInfo {
  id: string;
  anchor: google.maps.marker.AdvancedMarkerElement | null;
  position?: google.maps.LatLngLiteral;
  title: string;
  subtitle: string;
  details: string[];
}

const TAMIL_NADU_BOUNDS: google.maps.LatLngBoundsLiteral = {
  north: 13.65,
  south: 8.05,
  east: 80.45,
  west: 76.2,
};

const DETECTION_COLORS: Record<string, { bg: string; code: string }> = {
  flooded_area: { bg: "#0284c7", code: "F" },
  person: { bg: "#dc2626", code: "P" },
  damaged_building: { bg: "#d97706", code: "B" },
  vehicle: { bg: "#475569", code: "V" },
};

const FACILITY_COLORS: Record<string, { bg: string; code: string }> = {
  hospital: { bg: "#0f766e", code: "H" },
  shelter: { bg: "#0369a1", code: "S" },
  depot: { bg: "#4338ca", code: "D" },
};

function PinMarker({
  position,
  title,
  zIndex,
  bg,
  code,
  scale = 1,
  collisionBehavior,
  onSelect,
}: {
  position: google.maps.LatLngLiteral;
  title: string;
  zIndex: number;
  bg: string;
  code: string;
  scale?: number;
  collisionBehavior?: CollisionBehavior;
  onSelect: (anchor: google.maps.marker.AdvancedMarkerElement | null) => void;
}) {
  const [ref, marker] = useAdvancedMarkerRef();
  return (
    <AdvancedMarker
      ref={ref}
      position={position}
      title={title}
      zIndex={zIndex}
      collisionBehavior={collisionBehavior}
      onClick={() => onSelect(marker)}
    >
      <Pin background={bg} borderColor="#ffffff" glyphColor="#ffffff" glyphText={code} scale={scale} />
    </AdvancedMarker>
  );
}

function GoogleMapInner({
  center,
  features,
  assignments,
  blockedEdges,
  nodes,
  edges,
  facilities,
  layerFilter,
  highContrast,
  onFailureFallback,
}: GoogleMapFallbackLazyProps) {
  const apiStatus = useApiLoadingStatus();
  const [selectedInfo, setSelectedInfo] = useState<SelectedInfo | null>(null);

  const mapCenter = useMemo<google.maps.LatLngLiteral>(() => ({ lat: center[0], lng: center[1] }), [center]);
  const nodeLookup = useMemo(() => Object.fromEntries(nodes.map((n) => [n.node_id, n])), [nodes]);
  const blockedLookup = useMemo(() => Object.fromEntries(blockedEdges.map((b) => [b.edge_id, b])), [blockedEdges]);
  const closeInfo = useCallback(() => setSelectedInfo(null), []);

  if (apiStatus === APILoadingStatus.FAILED || apiStatus === APILoadingStatus.AUTH_FAILURE) {
    return (
      <div
        role="alert"
        className="flex h-[460px] flex-col items-center justify-center rounded-md border border-amber-300 bg-amber-50 p-6 text-center text-sm text-amber-950"
      >
        <p className="font-semibold">Google Maps failed to load.</p>
        <button
          type="button"
          onClick={onFailureFallback}
          className="mt-3 cursor-pointer rounded bg-sky-700 px-3 py-1.5 text-xs font-semibold text-white"
        >
          Switch to Offline Vector (MapLibre)
        </button>
      </div>
    );
  }

  return (
    <div className="relative h-[460px] w-full overflow-hidden rounded-md border border-slate-300">
      <GoogleMap
        defaultCenter={mapCenter}
        center={mapCenter}
        defaultZoom={15}
        minZoom={7}
        restriction={{ latLngBounds: TAMIL_NADU_BOUNDS, strictBounds: false }}
        mapId="DEMO_MAP_ID"
        mapTypeId="hybrid"
        gestureHandling="greedy"
        colorScheme={highContrast ? ColorScheme.DARK : ColorScheme.LIGHT}
        mapTypeControl={false}
        streetViewControl={false}
        fullscreenControl={true}
        internalUsageAttributionIds={["gmp_mcp_codeassist_v1_aistudio"]}
        style={{ width: "100%", height: "460px" }}
      >
        {(layerFilter === "all" || layerFilter === "roads") &&
          edges.map((edge) => {
            const nu = nodeLookup[edge.u];
            const nv = nodeLookup[edge.v];
            if (!nu || !nv) return null;
            const block = blockedLookup[edge.edge_id];
            return (
              <Polyline
                key={`g-road-${edge.edge_id}`}
                path={[
                  { lat: nu.lat, lng: nu.lon },
                  { lat: nv.lat, lng: nv.lon },
                ]}
                strokeColor={block ? "#dc2626" : "#475569"}
                strokeWeight={block ? 4.5 : 2.5}
                strokeOpacity={block ? 0 : 0.78}
                icons={
                  block
                    ? [
                        {
                          icon: { path: "M 0,-1 0,1", strokeOpacity: 1, strokeColor: "#dc2626", scale: 3.5 },
                          offset: "0",
                          repeat: "14px",
                        },
                      ]
                    : undefined
                }
              />
            );
          })}

        {(layerFilter === "all" || layerFilter === "routes") &&
          assignments.map((a) =>
            a.route_coordinates?.length > 1 ? (
              <Polyline
                key={`g-route-${a.assignment_id}`}
                path={a.route_coordinates.map(([lat, lng]) => ({ lat, lng }))}
                strokeColor={a.rerouted_around_blocks ? "#d97706" : "#16a34a"}
                strokeWeight={5}
                strokeOpacity={0.95}
              />
            ) : null
          )}

        {(layerFilter === "all" || layerFilter === "detections") &&
          features.map((feat, idx) => {
            const [lng, lat] = feat.geometry.coordinates;
            const p = feat.properties;
            const st = DETECTION_COLORS[p.class] ?? { bg: "#475569", code: "D" };
            return (
              <div key={p.detection_id}>
                <Circle
                  center={{ lat, lng }}
                  radius={p.confidence_radius_95_m}
                  strokeColor={st.bg}
                  strokeWeight={1.5}
                  fillColor={st.bg}
                  fillOpacity={0.16}
                  clickable={false}
                />
                <PinMarker
                  position={{ lat, lng }}
                  title={p.detection_id}
                  zIndex={100 + idx}
                  bg={st.bg}
                  code={st.code}
                  scale={0.85}
                  onSelect={(anchor) =>
                    setSelectedInfo({
                      id: p.detection_id,
                      anchor,
                      title: `${p.class.replace("_", " ").toUpperCase()} (${p.detection_id})`,
                      subtitle: `Confidence ${(p.confidence * 100).toFixed(0)}% · ±${p.confidence_radius_95_m.toFixed(1)}m`,
                      details: [`Coords: ${lat.toFixed(5)}, ${lng.toFixed(5)}`],
                    })
                  }
                />
              </div>
            );
          })}

        {(layerFilter === "all" || layerFilter === "roads") &&
          facilities.map((fac, idx) => {
            const fs = FACILITY_COLORS[fac.facility_type] ?? { bg: "#0369a1", code: "F" };
            return (
              <PinMarker
                key={fac.facility_id}
                position={{ lat: fac.latitude, lng: fac.longitude }}
                title={fac.name}
                zIndex={300 + idx}
                bg={fs.bg}
                code={fs.code}
                collisionBehavior={CollisionBehavior.REQUIRED_AND_HIDES_OPTIONAL}
                onSelect={(anchor) =>
                  setSelectedInfo({
                    id: fac.facility_id,
                    anchor,
                    title: fac.name,
                    subtitle: `${fac.facility_type.toUpperCase()} · Cap ${fac.capacity}`,
                    details: [`Coords: ${fac.latitude.toFixed(5)}, ${fac.longitude.toFixed(5)}`],
                  })
                }
              />
            );
          })}

        {selectedInfo && (
          <InfoWindow anchor={selectedInfo.anchor} position={selectedInfo.anchor ? undefined : selectedInfo.position} onClose={closeInfo} onCloseClick={closeInfo}>
            <div className="text-xs text-slate-900">
              <div className="font-bold">{selectedInfo.title}</div>
              <div>{selectedInfo.subtitle}</div>
              {selectedInfo.details.map((d, i) => (
                <div key={i}>{d}</div>
              ))}
            </div>
          </InfoWindow>
        )}
      </GoogleMap>
    </div>
  );
}

export default function GoogleMapFallbackLazy(props: GoogleMapFallbackLazyProps) {
  const apiKey = import.meta.env.VITE_GOOGLE_MAPS_API_KEY ?? "";
  if (!apiKey) {
    return (
      <div role="alert" className="flex h-[460px] flex-col items-center justify-center rounded-md border border-amber-300 bg-amber-50 p-6 text-center text-sm text-amber-950">
        <p className="font-semibold">Google Maps key not configured — use Offline Vector (MapLibre).</p>
        <button
          type="button"
          onClick={props.onFailureFallback}
          className="mt-3 cursor-pointer rounded bg-sky-700 px-3 py-1.5 text-xs font-semibold text-white"
        >
          Return to MapLibre
        </button>
      </div>
    );
  }
  return (
    <APIProvider apiKey={apiKey} libraries={["marker"]} language="en" region="IN">
      <GoogleMapInner {...props} />
    </APIProvider>
  );
}
