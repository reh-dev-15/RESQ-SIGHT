import type { StyleSpecification } from "maplibre-gl";
import { getMapConfig, type BasemapMode, type MapRuntimeConfig } from "./mapConfig";

export const STREETS_ATTRIBUTION = "© OpenStreetMap contributors © CARTO";
export const OSM_ATTRIBUTION = STREETS_ATTRIBUTION;
export const ESRI_ATTRIBUTION =
  "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community";
export const OFFLINE_ATTRIBUTION =
  "Offline Corridor Vector · © OpenStreetMap contributors · Optional ISRO Bhuvan reference";

export function getBasemapAttribution(mode: BasemapMode): string {
  switch (mode) {
    case "satellite":
      return `${ESRI_ATTRIBUTION} | ${STREETS_ATTRIBUTION}`;
    case "offline":
      return OFFLINE_ATTRIBUTION;
    case "high-contrast":
      return `High-Contrast Tactical Style · © OpenStreetMap contributors`;
    case "streets":
    default:
      return STREETS_ATTRIBUTION;
  }
}

export function getBasemapStyle(
  mode: BasemapMode,
  config: MapRuntimeConfig = getMapConfig()
): StyleSpecification {
  if (mode === "satellite") {
    return {
      version: 8,
      name: "ResQ-Sight Esri World Imagery",
      sources: {
        "esri-satellite": {
          type: "raster",
          tiles: [config.satelliteTileTemplate],
          tileSize: 256,
          maxzoom: 19,
          attribution: ESRI_ATTRIBUTION,
        },
      },
      layers: [
        {
          id: "satellite-background",
          type: "background",
          paint: { "background-color": "#0f172a" },
        },
        {
          id: "esri-satellite-tiles",
          type: "raster",
          source: "esri-satellite",
          paint: {
            "raster-brightness-max": 0.92,
            "raster-contrast": 0.1,
          },
        },
      ],
    };
  }

  if (mode === "high-contrast") {
    return {
      version: 8,
      name: "ResQ-Sight High Contrast Tactical",
      sources: {
        "offline-corridor": {
          type: "geojson",
          data: config.offlineGeojsonPath,
        },
      },
      layers: [
        {
          id: "hc-bg",
          type: "background",
          paint: { "background-color": "#020617" },
        },
        {
          id: "hc-urban-blocks",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "urban_block"],
          paint: {
            "fill-color": "#0f172a",
            "fill-opacity": 0.75,
            "fill-outline-color": "#334155",
          },
        },
        {
          id: "hc-greenbelt",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "greenbelt"],
          paint: {
            "fill-color": "#064e3b",
            "fill-opacity": 0.55,
          },
        },
        {
          id: "hc-wetland",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "wetland"],
          paint: {
            "fill-color": "#075985",
            "fill-opacity": 0.7,
            "fill-outline-color": "#38bdf8",
          },
        },
        {
          id: "hc-water-corridor",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "waterway"],
          paint: {
            "fill-color": "#0369a1",
            "fill-opacity": 0.9,
            "fill-outline-color": "#7dd3fc",
          },
        },
        {
          id: "hc-sector-boundary",
          type: "line",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "sector_boundary"],
          paint: {
            "line-color": "#facc15",
            "line-width": 1.5,
            "line-dasharray": [4, 3],
          },
        },
        {
          id: "hc-base-roads",
          type: "line",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "corridor_road"],
          layout: {
            "line-cap": "round",
            "line-join": "round",
          },
          paint: {
            "line-color": "#e2e8f0",
            "line-width": ["case", ["==", ["get", "road_class"], "arterial"], 6, 3.5],
            "line-opacity": 0.8,
          },
        },
      ],
    };
  }

  if (mode === "offline") {
    return {
      version: 8,
      name: "ResQ-Sight Offline Local Vector",
      sources: {
        "offline-corridor": {
          type: "geojson",
          data: config.offlineGeojsonPath,
        },
      },
      layers: [
        {
          id: "offline-bg",
          type: "background",
          paint: { "background-color": "#e9eff5" },
        },
        {
          id: "offline-land-blocks",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "urban_block"],
          paint: {
            "fill-color": "#f8fafc",
            "fill-opacity": 0.92,
            "fill-outline-color": "#cbd5e1",
          },
        },
        {
          id: "offline-greenbelt",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "greenbelt"],
          paint: {
            "fill-color": "#d1fae5",
            "fill-opacity": 0.8,
            "fill-outline-color": "#6ee7b7",
          },
        },
        {
          id: "offline-wetland",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "wetland"],
          paint: {
            "fill-color": "#bae6fd",
            "fill-opacity": 0.72,
            "fill-outline-color": "#0284c7",
          },
        },
        {
          id: "offline-water-corridor",
          type: "fill",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "waterway"],
          paint: {
            "fill-color": "#7dd3fc",
            "fill-opacity": 0.9,
            "fill-outline-color": "#0369a1",
          },
        },
        {
          id: "offline-sector-boundary",
          type: "line",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "sector_boundary"],
          paint: {
            "line-color": "#64748b",
            "line-width": 1.5,
            "line-dasharray": [5, 3],
          },
        },
        {
          id: "offline-corridor-road-casing",
          type: "line",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "corridor_road"],
          layout: {
            "line-cap": "round",
            "line-join": "round",
          },
          paint: {
            "line-color": "#64748b",
            "line-width": ["case", ["==", ["get", "road_class"], "arterial"], 7.5, 5],
            "line-opacity": 0.75,
          },
        },
        {
          id: "offline-corridor-roads",
          type: "line",
          source: "offline-corridor",
          filter: ["==", ["get", "kind"], "corridor_road"],
          layout: {
            "line-cap": "round",
            "line-join": "round",
          },
          paint: {
            "line-color": ["case", ["==", ["get", "road_class"], "arterial"], "#fef3c7", "#ffffff"],
            "line-width": ["case", ["==", ["get", "road_class"], "arterial"], 5, 3],
          },
        },
      ],
    };
  }

  // Default "streets": CARTO Voyager raster tiles with subtle desaturation so operational pins stay dominant
  return {
    version: 8,
    name: "ResQ-Sight CARTO Voyager Streets",
    sources: {
      "osm-streets": {
        type: "raster",
        tiles: [config.osmTileTemplate],
        tileSize: 256,
        maxzoom: 19,
        attribution: STREETS_ATTRIBUTION,
      },
    },
    layers: [
      {
        id: "streets-background",
        type: "background",
        paint: { "background-color": "#f1f5f9" },
      },
      {
        id: "osm-streets-tiles",
        type: "raster",
        source: "osm-streets",
        paint: {
          "raster-saturation": -0.15,
          "raster-brightness-min": 0.04,
          "raster-opacity": 0.96,
        },
      },
    ],
  };
}
