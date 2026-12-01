import { useCallback, useEffect, useMemo, useState } from "react";
import {
  buildDetectionsGeoJSON,
  buildFacilitiesGeoJSON,
  buildRoadsGeoJSON,
  buildRoutesGeoJSON,
  buildUncertaintyCirclesGeoJSON,
  buildZoneBadgesGeoJSON,
  getVisibleLayerFlags,
  type LayerFilterMode,
  type RouteViewMode,
} from "../../map/geojsonBuilders";
import {
  DEFAULT_TILE_ERROR_THRESHOLD,
  getMapConfig,
  hasReachedTileFailureThreshold,
  resolveEffectiveBasemap,
  type BasemapMode,
} from "../../map/mapConfig";
import type { BlockedEdge, DetectionFeature, ResourceAssignment, ZonePriority } from "../../types";

interface UseMapLayersInput {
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
  routeViewMode: RouteViewMode;
  selectedBasemap: BasemapMode;
  highContrast: boolean;
  tileErrorThreshold?: number;
}

export function useMapLayers({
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
  tileErrorThreshold = DEFAULT_TILE_ERROR_THRESHOLD,
}: UseMapLayersInput) {
  const [isOnline, setIsOnline] = useState<boolean>(() =>
    typeof navigator !== "undefined" ? navigator.onLine : true
  );
  const [tileErrorCount, setTileErrorCount] = useState<number>(0);

  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, []);

  const mapConfig = useMemo(() => getMapConfig(), []);

  // Pre-warm CacheStorage for local offline GeoJSON corridor geometry when available
  useEffect(() => {
    if (typeof window === "undefined" || !("caches" in window)) return;
    let cancelled = false;
    window.caches
      .open(mapConfig.tileCacheName)
      .then((cache) => {
        if (!cancelled) {
          return cache.add(mapConfig.offlineGeojsonPath).catch(() => undefined);
        }
        return undefined;
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [mapConfig.offlineGeojsonPath, mapConfig.tileCacheName]);

  const detectionsGeoJSON = useMemo(
    () => buildDetectionsGeoJSON(features, zones, priorities),
    [features, zones, priorities]
  );

  const uncertaintyCirclesGeoJSON = useMemo(
    () => buildUncertaintyCirclesGeoJSON(features),
    [features]
  );

  const facilitiesGeoJSON = useMemo(() => buildFacilitiesGeoJSON(facilities), [facilities]);

  const roadsGeoJSON = useMemo(
    () => buildRoadsGeoJSON(nodes, edges, blockedEdges),
    [nodes, edges, blockedEdges]
  );

  const routesGeoJSON = useMemo(
    () => buildRoutesGeoJSON(assignments, routeViewMode),
    [assignments, routeViewMode]
  );

  const zoneBadgesGeoJSON = useMemo(
    () => buildZoneBadgesGeoJSON(zones, priorities),
    [zones, priorities]
  );

  const visibility = useMemo(
    () => getVisibleLayerFlags(layerFilter, routeViewMode),
    [layerFilter, routeViewMode]
  );

  const hasTileError = hasReachedTileFailureThreshold(tileErrorCount, tileErrorThreshold);

  const { effectiveBasemap, offlineActive } = useMemo(
    () => resolveEffectiveBasemap(selectedBasemap, isOnline, hasTileError, highContrast),
    [selectedBasemap, isOnline, hasTileError, highContrast]
  );

  const triggerTileError = useCallback(() => {
    setTileErrorCount((prev) => prev + 1);
  }, []);

  const retryOnlineTiles = useCallback(() => {
    setTileErrorCount(0);
  }, []);

  return {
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
  };
}
