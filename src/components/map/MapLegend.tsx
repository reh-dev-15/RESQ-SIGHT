interface MapLegendProps {
  highContrast: boolean;
  attribution: string;
}

export function MapLegend({ highContrast, attribution }: MapLegendProps) {
  const mutedCls = highContrast ? "text-yellow-300" : "text-slate-600";
  const boxCls = highContrast ? "border-white bg-black text-white" : "border-slate-200 bg-slate-50 text-slate-800";

  return (
    <div className={`mt-2.5 rounded-md border px-3 py-2 text-xs ${boxCls}`} aria-label="Map legend and attribution">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
        <span className="font-bold">Detections:</span>
        <span className="inline-flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-red-600" aria-hidden="true" />
          [P] Person
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-sky-600" aria-hidden="true" />
          [F] Flood Zone
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-amber-600" aria-hidden="true" />
          [B] Damaged Bldg
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-slate-600" aria-hidden="true" />
          [V] Vehicle
        </span>

        <span className="font-bold">Priority Badges:</span>
        <span>[!] CRITICAL</span>
        <span>[H] HIGH</span>
        <span>[M] MEDIUM</span>
        <span>[-] LOW</span>
      </div>

      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span>
            <strong className={highContrast ? "text-rose-300" : "text-red-700"}>- - - Blocked Road</strong> ·{" "}
            <span>&mdash; Open Road</span>
          </span>
          <span>
            <strong className={highContrast ? "text-yellow-300" : "text-amber-700"}>&mdash; Hazard Detour</strong> ·{" "}
            <strong className={highContrast ? "text-emerald-300" : "text-emerald-700"}>&mdash; Direct Corridor</strong> ·{" "}
            <span className={mutedCls}>- - Baseline</span>
          </span>
          <span>Facilities: [H] Hospital · [S] Shelter · [D] Depot</span>
          <span>Shaded Rings: 95% Georef Uncertainty (m)</span>
        </div>
        <div className={`text-[11px] ${mutedCls}`}>{attribution}</div>
      </div>
    </div>
  );
}
