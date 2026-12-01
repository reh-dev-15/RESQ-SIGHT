// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { useState, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OperationalMap } from "../../src/components/OperationalMap";
import type { LayerFilterMode } from "../../src/map/geojsonBuilders";
import type { BlockedEdge, DetectionFeature, ResourceAssignment, ZonePriority } from "../../src/types";

// Lightweight jsdom mock for MapLibre WebGL canvas while preserving real React markers, sources, popups & DOM tree
vi.mock("maplibre-gl", () => ({
  addProtocol: vi.fn(),
  setWorkerUrl: vi.fn(),
}));

vi.mock("maplibre-gl/dist/maplibre-gl-worker.mjs?url", () => ({
  default: "/mock-maplibre-worker.mjs",
}));

vi.mock("pmtiles", () => ({
  Protocol: class {
    tile = vi.fn();
  },
}));

let latestMapErrorHandler: ((evt: { sourceId?: string; error?: { status?: number } }) => void) | undefined;

vi.mock("react-map-gl/maplibre", () => ({
  default: ({
    children,
    id,
    onError,
  }: {
    children?: ReactNode;
    id?: string;
    onError?: (evt: { sourceId?: string; error?: { status?: number } }) => void;
  }) => {
    latestMapErrorHandler = onError;
    return (
      <div data-testid="mock-maplibre-canvas" id={id}>
        {children}
      </div>
    );
  },
  Source: ({ id, children }: { id: string; children?: ReactNode }) => (
    <div data-testid={`source-${id}`}>{children}</div>
  ),
  Layer: ({ id }: { id: string }) => <div data-testid={`layer-${id}`} />,
  Marker: ({ children }: { children?: ReactNode }) => <div data-testid="map-marker">{children}</div>,
  Popup: ({ children, onClose }: { children?: ReactNode; onClose?: () => void }) => (
    <div role="dialog" aria-label="Feature details popup" data-testid="map-popup">
      {children}
      <button type="button" onClick={onClose}>
        Dismiss Popup
      </button>
    </div>
  ),
  NavigationControl: () => <div data-testid="nav-control" />,
  ScaleControl: () => <div data-testid="scale-control" />,
}));

const sampleFeatures: DetectionFeature[] = [
  {
    type: "Feature",
    id: "FRAME-0015-D03",
    geometry: { type: "Point", coordinates: [80.2262, 13.0067] },
    properties: {
      detection_id: "FRAME-0015-D03",
      frame_id: "FRAME-0015",
      timestamp_iso: "2026-11-30T14:05:12Z",
      class: "flooded_area",
      confidence: 0.94,
      bbox_xyxy: [720, 440, 1210, 760],
      confidence_radius_95_m: 12.0,
      uncertainty_tier: "MODERATE",
      source_type: "uav",
    },
  },
];

const sampleZones = [
  {
    zone_id: "ZONE-C2",
    name: "Saidapet Bridge & Market Approach",
    center_lat: 13.0075,
    center_lon: 80.2274,
    population_exposed: 380,
  },
];

const samplePriorities: ZonePriority[] = [
  {
    rank: 1,
    zone_id: "ZONE-C2",
    zone_name: "Saidapet Bridge & Market Approach",
    priority_score: 94.9,
    priority_level: "CRITICAL",
    priority_icon: "[!]",
    breakdown: {
      damage_severity_term: 0.78,
      people_at_risk_term: 0.7,
      vulnerability_term: 1.08,
      inaccessibility_term: 1.25,
      multiplicative_core_points: 82,
      time_factor_points: 9.9,
      uncertainty_caution_points: 3,
      total_score: 94.9,
    },
    explanation: "Flooded bridge approach.",
  },
];

const sampleNodes = [
  { node_id: "N1", name: "Guindy Hospital", lat: 13.0059, lon: 80.2251 },
  { node_id: "N2", name: "Saidapet Bridge", lat: 13.0075, lon: 80.2274 },
];

const sampleEdges = [
  { edge_id: "E1", u: "N1", v: "N2", road_name: "Anna Salai Hospital Ave", road_type: "arterial" },
];

const sampleBlocked: BlockedEdge[] = [
  {
    edge_id: "E1",
    road_name: "Anna Salai Hospital Ave",
    reason: "Flooded area within 4.3m",
    trigger_detection_id: "FRAME-0015-D03",
    clearance_distance_m: 4.3,
    hazard_buffer_m: 47.0,
  },
];

const sampleFacilities = [
  {
    facility_id: "FAC-HOSP-1",
    name: "Guindy District General Hospital",
    facility_type: "hospital",
    latitude: 13.0059,
    longitude: 80.2251,
    capacity: 220,
  },
];

const sampleAssignments: ResourceAssignment[] = [
  {
    assignment_id: "DISPATCH-01",
    resource_id: "RES-AMB-01",
    resource_name: "ALS Trauma Ambulance 1",
    resource_type: "ambulance",
    target_zone_id: "ZONE-C2",
    target_zone_name: "Saidapet Bridge & Market Approach",
    priority_level: "CRITICAL",
    priority_score: 94.9,
    route_node_ids: ["N1", "N2"],
    route_coordinates: [
      [13.0059, 80.2251],
      [13.0075, 80.2274],
    ],
    baseline_coordinates: [
      [13.0059, 80.2251],
      [13.0075, 80.2274],
    ],
    distance_m: 310,
    eta_minutes: 0.8,
    rerouted_around_blocks: true,
    detour_delta_m: 180,
    rationale: "Detour route.",
    status: "PROPOSED",
    commander_note: "",
  },
];

function Harness({
  onExplain = vi.fn(),
}: {
  onExplain?: (zoneId: string) => void;
}) {
  const [layerFilter, setLayerFilter] = useState<LayerFilterMode>("all");
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>("ZONE-C2");
  const [selectedDetectionId, setSelectedDetectionId] = useState<string | null>(null);

  return (
    <OperationalMap
      center={[13.0085, 80.2285]}
      features={sampleFeatures}
      assignments={sampleAssignments}
      blockedEdges={sampleBlocked}
      nodes={sampleNodes}
      edges={sampleEdges}
      facilities={sampleFacilities}
      zones={sampleZones}
      priorities={samplePriorities}
      layerFilter={layerFilter}
      onLayerFilterChange={setLayerFilter}
      highContrast={false}
      selectedZoneId={selectedZoneId}
      onSelectZone={setSelectedZoneId}
      selectedDetectionId={selectedDetectionId}
      onSelectDetection={setSelectedDetectionId}
      onExplainZoneClick={onExplain}
    />
  );
}

describe("OperationalMap Component, Keyboard Controls, Offline Fallback & Accessibility", () => {
  afterEach(() => {
    cleanup();
    Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
  });

  it("renders MapLibre by default, toggles GeoJSON sources with layer buttons, and handles keyboard events", () => {
    const onExplain = vi.fn();
    render(<Harness onExplain={onExplain} />);

    // Default engine is Offline Vector (MapLibre)
    const maplibreBtn = screen.getByRole("button", { name: "Offline Vector (MapLibre)" });
    expect(maplibreBtn).toHaveAttribute("aria-pressed", "true");

    // All sources mounted initially
    expect(screen.getByTestId("source-detections-src")).toBeInTheDocument();
    expect(screen.getByTestId("source-uncertainty-circles-src")).toBeInTheDocument();
    expect(screen.getByTestId("source-roads-src")).toBeInTheDocument();
    expect(screen.getByTestId("source-routes-src")).toBeInTheDocument();

    // Switch layer filter to "roads" -> detections & routes unmount
    fireEvent.click(screen.getByRole("button", { name: "roads" }));
    expect(screen.queryByTestId("source-detections-src")).not.toBeInTheDocument();
    expect(screen.queryByTestId("source-routes-src")).not.toBeInTheDocument();
    expect(screen.getByTestId("source-roads-src")).toBeInTheDocument();

    // Restore "all" and click detection marker -> popup opens with "Why this zone?"
    fireEvent.click(screen.getByRole("button", { name: "all" }));
    const detMarker = screen.getByRole("button", {
      name: /Flood Zone, 95% uncertainty 12 metres, priority CRITICAL/i,
    });
    fireEvent.click(detMarker);

    const popup = screen.getByTestId("map-popup");
    expect(popup).toHaveTextContent("Confidence: 94%");
    expect(popup).toHaveTextContent("2026-11-30T14:05:12Z");

    fireEvent.click(screen.getAllByRole("button", { name: "Why this zone?" })[0]);
    expect(onExplain).toHaveBeenCalledWith("ZONE-C2");

    // Keyboard Escape closes popup, ArrowRight & + pan/zoom map application container
    const appContainer = screen.getByRole("application", {
      name: /Interactive Tamil Nadu disaster assessment map/i,
    });
    fireEvent.keyDown(appContainer, { key: "ArrowRight" });
    fireEvent.keyDown(appContainer, { key: "+" });
    fireEvent.keyDown(appContainer, { key: "Escape" });
    expect(screen.queryByTestId("map-popup")).not.toBeInTheDocument();
  });

  it("shows Offline map active banner when navigator.onLine is false", () => {
    Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
    render(<Harness />);
    expect(screen.getByRole("status")).toHaveTextContent("Offline map active");
  });

  it("falls back automatically to offline vector basemap after multiple tile errors (403/429/5xx) and announces in aria-live", () => {
    const { container } = render(<Harness />);
    expect(screen.queryByText(/Offline map active \(tile server unavailable\)/i)).not.toBeInTheDocument();

    // First 2 tile errors stay below threshold (avoids single-tile flicker)
    act(() => {
      latestMapErrorHandler?.({ sourceId: "osm-streets", error: { status: 403 } });
      latestMapErrorHandler?.({ sourceId: "osm-streets", error: { status: 429 } });
    });
    expect(screen.queryByText(/Offline map active \(tile server unavailable\)/i)).not.toBeInTheDocument();

    // 3rd tile failure triggers automatic switch to local offline vector corridor
    act(() => {
      latestMapErrorHandler?.({ sourceId: "osm-streets", error: { status: 503 } });
    });
    expect(screen.getByRole("status")).toHaveTextContent("Offline map active (tile server unavailable)");
    expect(screen.getByText("Adyar River")).toBeInTheDocument();
    expect(screen.getByText("VELACHERY")).toBeInTheDocument();

    const liveRegion = container.querySelector('[aria-live="polite"]');
    expect(liveRegion).toHaveTextContent("Offline map active (tile server unavailable)");

    // Clicking Retry Online Tiles clears fallback back to online streets
    fireEvent.click(screen.getByRole("button", { name: "Retry Online Tiles" }));
    expect(screen.queryByText(/Offline map active \(tile server unavailable\)/i)).not.toBeInTheDocument();
  });

  it("passes axe-core automated accessibility audit with zero violations", async () => {
    const { container } = render(<Harness />);
    const results = await axe.run(container, {
      rules: {
        // jsdom does not render CSS paint/canvas contrast
        "color-contrast": { enabled: false },
      },
    });
    expect(results.violations).toEqual([]);
  });
});
