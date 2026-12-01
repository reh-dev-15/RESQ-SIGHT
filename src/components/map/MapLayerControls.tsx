import type { LayerFilterMode, RouteViewMode } from "../../map/geojsonBuilders";
import type { BasemapMode, MapEnginePreference } from "../../map/mapConfig";

interface MapLayerControlsProps {
  preferredEngine: MapEnginePreference;
  onEngineChange: (engine: MapEnginePreference) => void;
  basemap: BasemapMode;
  onBasemapChange: (mode: BasemapMode) => void;
  layerFilter: LayerFilterMode;
  onLayerFilterChange: (mode: LayerFilterMode) => void;
  routeViewMode: RouteViewMode;
  onRouteViewModeChange: (mode: RouteViewMode) => void;
  onResetBounds: () => void;
  highContrast: boolean;
}

export function MapLayerControls({
  preferredEngine,
  onEngineChange,
  basemap,
  onBasemapChange,
  layerFilter,
  onLayerFilterChange,
  routeViewMode,
  onRouteViewModeChange,
  onResetBounds,
  highContrast,
}: MapLayerControlsProps) {
  const inactiveCls = highContrast ? "text-yellow-300 hover:bg-slate-900" : "text-slate-700 hover:bg-slate-100";
  const borderCls = highContrast ? "border-white" : "border-slate-300";

  return (
    <div className="flex flex-wrap items-center gap-2">
      {/* Default MapLibre vs Optional Google Toggle */}
      <div className={`flex items-center gap-1 rounded-md border p-1 ${borderCls}`} role="group" aria-label="Map engine selector">
        {(
          [
            { id: "maplibre", label: "Offline Vector (MapLibre)" },
            { id: "google", label: "Google Map" },
          ] as const
        ).map((eng) => (
          <button
            key={eng.id}
            type="button"
            onClick={() => onEngineChange(eng.id)}
            aria-pressed={preferredEngine === eng.id}
            className={`cursor-pointer whitespace-nowrap rounded px-2.5 py-1 text-xs font-semibold ${
              preferredEngine === eng.id
                ? highContrast
                  ? "bg-yellow-300 text-black"
                  : "bg-emerald-700 text-white"
                : inactiveCls
            }`}
          >
            {eng.label}
          </button>
        ))}
      </div>

      {/* Basemap Switcher */}
      {preferredEngine === "maplibre" && (
        <div className={`flex items-center gap-1 rounded-md border p-1 ${borderCls}`} role="group" aria-label="Basemap style selector">
          {(
            [
              { id: "streets", label: "Streets" },
              { id: "satellite", label: "Satellite" },
              { id: "high-contrast", label: "High Contrast" },
              { id: "offline", label: "Offline" },
            ] as const
          ).map((bm) => (
            <button
              key={bm.id}
              type="button"
              onClick={() => onBasemapChange(bm.id)}
              aria-pressed={basemap === bm.id}
              className={`cursor-pointer whitespace-nowrap rounded px-2 py-1 text-xs font-semibold ${
                basemap === bm.id
                  ? highContrast
                    ? "bg-yellow-300 text-black"
                    : "bg-sky-700 text-white"
                  : inactiveCls
              }`}
            >
              {bm.label}
            </button>
          ))}
        </div>
      )}

      {/* GeoJSON Layer Filter */}
      <div className={`flex items-center gap-1 rounded-md border p-1 ${borderCls}`} role="group" aria-label="Map layer filters">
        {(["all", "detections", "routes", "roads"] as const).map((mode) => (
          <button
            key={mode}
            type="button"
            onClick={() => onLayerFilterChange(mode)}
            aria-pressed={layerFilter === mode}
            className={`cursor-pointer whitespace-nowrap rounded px-2.5 py-1 text-xs font-semibold capitalize ${
              layerFilter === mode
                ? highContrast
                  ? "bg-yellow-300 text-black"
                  : "bg-slate-900 text-white"
                : inactiveCls
            }`}
          >
            {mode}
          </button>
        ))}
      </div>

      {/* Before/After Route Comparison Toggle */}
      {(layerFilter === "all" || layerFilter === "routes") && (
        <div className={`flex items-center gap-1 rounded-md border p-1 ${borderCls}`} role="group" aria-label="Route comparison mode">
          {(
            [
              { id: "both", label: "Before + Detour" },
              { id: "detour", label: "Detours Only" },
              { id: "baseline", label: "Baseline Only" },
            ] as const
          ).map((rv) => (
            <button
              key={rv.id}
              type="button"
              onClick={() => onRouteViewModeChange(rv.id)}
              aria-pressed={routeViewMode === rv.id}
              className={`cursor-pointer whitespace-nowrap rounded px-2 py-1 text-xs font-semibold ${
                routeViewMode === rv.id
                  ? highContrast
                    ? "bg-yellow-300 text-black"
                    : "bg-amber-700 text-white"
                  : inactiveCls
              }`}
            >
              {rv.label}
            </button>
          ))}
        </div>
      )}

      <button
        type="button"
        onClick={onResetBounds}
        className={`cursor-pointer whitespace-nowrap rounded-md border px-2.5 py-1.5 text-xs font-semibold ${borderCls} ${inactiveCls}`}
      >
        Fit Corridor
      </button>
    </div>
  );
}
