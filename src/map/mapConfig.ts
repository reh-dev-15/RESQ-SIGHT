export type MapEnginePreference = "maplibre" | "google";
export type BasemapMode = "streets" | "satellite" | "high-contrast" | "offline";

export const TAMIL_NADU_MAX_BOUNDS: [[number, number], [number, number]] = [
  [76.2, 8.05], // [westLon, southLat]
  [80.45, 13.65], // [eastLon, northLat]
];

export const CHENNAI_CORRIDOR_BOUNDS: [[number, number], [number, number]] = [
  [80.221, 13.003],
  [80.236, 13.014],
];

export const CHENNAI_DEFAULT_CENTER: [number, number] = [80.2285, 13.0085];
export const DEFAULT_MAP_ZOOM = 15;
export const MIN_MAP_ZOOM = 7;
export const MAX_MAP_ZOOM = 19;
export const DEFAULT_TILE_ERROR_THRESHOLD = 3;

export const ALLOWED_TILE_HOSTS = new Set<string>([
  "a.basemaps.cartocdn.com",
  "b.basemaps.cartocdn.com",
  "c.basemaps.cartocdn.com",
  "d.basemaps.cartocdn.com",
  "basemaps.cartocdn.com",
  "server.arcgisonline.com",
]);

export const DEFAULT_OSM_TILE_TEMPLATE = "https://a.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png";
export const DEFAULT_SATELLITE_TILE_TEMPLATE =
  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
export const DEFAULT_OFFLINE_GEOJSON_PATH = "/tiles/chennai_corridor_offline.geojson";
export const DEFAULT_OFFLINE_PMTILES_PATH = "/tiles/chennai.pmtiles";

export interface MapRuntimeConfig {
  osmTileTemplate: string;
  satelliteTileTemplate: string;
  offlineGeojsonPath: string;
  offlinePmtilesPath: string;
  tileCacheName: string;
}

/**
 * Validate that a tile URL or path is either a safe local `/tiles/` path
 * or an HTTPS URL on an explicitly allow-listed tile host.
 */
export function validateTileUrl(rawUrl: string, fallbackUrl: string): string {
  const candidate = (rawUrl || "").trim();
  if (!candidate) return fallbackUrl;

  if (candidate.startsWith("/tiles/") && !candidate.includes("..")) {
    return candidate;
  }

  try {
    const normalized = candidate.replace(/\{[xyz]\}/gi, "0");
    const parsed = new URL(normalized);
    if (parsed.protocol !== "https:") {
      return fallbackUrl;
    }
    if (!ALLOWED_TILE_HOSTS.has(parsed.hostname.toLowerCase())) {
      return fallbackUrl;
    }
    return candidate;
  } catch {
    return fallbackUrl;
  }
}

export function getMapConfig(env: Record<string, string | undefined> = import.meta.env ?? {}): MapRuntimeConfig {
  return {
    osmTileTemplate: validateTileUrl(env.VITE_OSM_TILE_URL ?? "", DEFAULT_OSM_TILE_TEMPLATE),
    satelliteTileTemplate: validateTileUrl(env.VITE_SATELLITE_TILE_URL ?? "", DEFAULT_SATELLITE_TILE_TEMPLATE),
    offlineGeojsonPath: validateTileUrl(env.VITE_OFFLINE_GEOJSON_URL ?? "", DEFAULT_OFFLINE_GEOJSON_PATH),
    offlinePmtilesPath: validateTileUrl(env.VITE_OFFLINE_PMTILES_URL ?? "", DEFAULT_OFFLINE_PMTILES_PATH),
    tileCacheName: "resqsight-tiles-v1",
  };
}

export function hasReachedTileFailureThreshold(
  tileErrorCount: number,
  threshold: number = DEFAULT_TILE_ERROR_THRESHOLD
): boolean {
  return tileErrorCount >= threshold;
}

export interface MapEngineResolution {
  activeEngine: "maplibre" | "google";
  googleFallbackNotice: string | null;
}

export function resolveMapEngineState(
  preferredEngine: MapEnginePreference,
  googleApiKey: string | undefined,
  isOnline: boolean
): MapEngineResolution {
  if (preferredEngine === "maplibre") {
    return { activeEngine: "maplibre", googleFallbackNotice: null };
  }
  const hasKey = Boolean((googleApiKey ?? "").trim());
  if (!hasKey) {
    return {
      activeEngine: "maplibre",
      googleFallbackNotice: "Google Maps key not configured — running offline-capable MapLibre basemap.",
    };
  }
  if (!isOnline) {
    return {
      activeEngine: "maplibre",
      googleFallbackNotice: "No network connection detected — switched from Google Maps to offline MapLibre.",
    };
  }
  return { activeEngine: "google", googleFallbackNotice: null };
}

export function resolveEffectiveBasemap(
  selectedBasemap: BasemapMode,
  isOnline: boolean,
  hasTileError: boolean,
  highContrast: boolean
): { effectiveBasemap: BasemapMode; offlineActive: boolean } {
  if (!isOnline || hasTileError) {
    return { effectiveBasemap: "offline", offlineActive: true };
  }
  if (highContrast && selectedBasemap === "streets") {
    return { effectiveBasemap: "high-contrast", offlineActive: false };
  }
  return {
    effectiveBasemap: selectedBasemap,
    offlineActive: selectedBasemap === "offline",
  };
}
