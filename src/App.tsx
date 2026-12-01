import { useCallback, useEffect, useMemo, useState, type KeyboardEvent } from "react";
import {
  AlertTriangle,
  Cpu,
  Download,
  Eye,
  Film,
  Layers,
  MapPin,
  Radio,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { OperationalMap } from "./components/OperationalMap";
import type { AuditEntry, MissionPayload, ResourceAssignment } from "./types";

const ROAD_SIM_OPTIONS = [
  { edgeId: "E4", label: "E4 · Velachery Causeway" },
  { edgeId: "E10", label: "E10 · Adyar Canal Bridge East" },
  { edgeId: "E13", label: "E13 · Adyar Bund Approach" },
  { edgeId: "E8", label: "E8 · School Lane North" },
];

const DEMO_SCRIPT_STEPS = [
  "1. Baseline Triage (0–15s): Inspect the Chennai Adyar–Velachery Impact Banner — 5 road segments are blocked by UAV & SAR flood buffers, isolating Zone E1 (Adyar Canal) as boat-only while rerouting ambulances (+415 m) to Zone W4.",
  "2. Georef Noise-Stress Check (15–30s): Scroll to Georeferencing Accuracy — clean synthetic GCP error is 1.39 m, and 40-trial GNSS (3.2m) + IMU (1.4°) stress rises realistically to 5.11 m (<10m target) with 98.1% empirical 95% circle capture.",
  "3. Video & Multi-Sensor Proof (30–45s): Play the rendered H.264 annotated UAV MP4 and inspect SAR C-band VV backscatter drops (<= -16 dB) alongside VisDrone/xBD YOLO precision/recall and Jetson EDGE_MODE=1 benchmarks.",
  "4. Agent Disagreement & Hungarian Dispatch (45–65s): Review CoordinatorRecovery resolving a low-confidence / ±8.1 m uncertainty flag, compare Deterministic vs. Gemini advisories, and see Exact Hungarian Matching beat naive greedy dispatch.",
  "5. Live What-If & Commander Loop (65–80s): Slide Available Units down to 3 or toggle Edge Mode / road block E8 to watch paths recompute live, then click Approve on DISPATCH-01 to log a Commander override.",
  "6. Resilience & Accessibility (80–90s): Switch basemaps (Streets / Satellite / High Contrast / local Offline GeoJSON-PMTiles) on the default Offline Vector (MapLibre) map, optionally toggle Google Map, and test keyboard Arrow/Enter navigation.",
];

export default function App() {
  const [data, setData] = useState<MissionPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Simulator & Display Controls
  const [highContrast, setHighContrast] = useState<boolean>(false);
  const [edgeMode, setEdgeMode] = useState<boolean>(false);
  const [teamsCount, setTeamsCount] = useState<number>(6);
  const [manualBlocked, setManualBlocked] = useState<string[]>([]);
  const [layerFilter, setLayerFilter] = useState<"all" | "detections" | "routes" | "roads">("all");
  const [mediaTab, setMediaTab] = useState<"video" | "frames">("video");
  const [showDemoScript, setShowDemoScript] = useState<boolean>(false);
  const [quotaExceeded, setQuotaExceeded] = useState<boolean>(false);
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null);
  const [selectedDetectionId, setSelectedDetectionId] = useState<string | null>(null);
  const [selectedFrameIdx, setSelectedFrameIdx] = useState<number>(0);
  const [alertLang, setAlertLang] = useState<string>("en");
  const [liveAnnouncement, setLiveAnnouncement] = useState<string>("");

  // Commander Human-in-the-Loop local decision overrides
  const [commanderOverrides, setCommanderOverrides] = useState<
    Record<string, { status: string; note: string; targetZoneId?: string }>
  >({});
  const [commanderAuditExtras, setCommanderAuditExtras] = useState<AuditEntry[]>([]);
  const [editingAssignmentId, setEditingAssignmentId] = useState<string | null>(null);
  const [editZoneSelection, setEditZoneSelection] = useState<string>("");
  const [editNoteText, setEditNoteText] = useState<string>("");

  const fetchMission = useCallback(
    async (edge: boolean, teams: number, blocked: string[]) => {
      setLoading(true);
      setError(null);
      try {
        const qs = new URLSearchParams({
          edge: edge ? "1" : "0",
          teams: String(teams),
        });
        if (blocked.length > 0) {
          qs.set("blocked", blocked.join(","));
        }
        const res = await fetch(`/api/mission?${qs.toString()}`);
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.error || `Request failed (${res.status})`);
        }
        const json: MissionPayload = await res.json();
        setData(json);
        if (json.mission.priorities.length > 0) {
          setSelectedZoneId((prev) => prev ?? json.mission.priorities[0].zone_id);
        }
        setLiveAnnouncement(
          `Simulation updated: ${json.mission.priorities.length} zones ranked, ${json.mission.assignments.length} units assigned, ${json.mission.blocked_edges.length} road cuts active.`
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load mission data");
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    fetchMission(edgeMode, teamsCount, manualBlocked);
  }, [edgeMode, teamsCount, manualBlocked, fetchMission]);

  useEffect(() => {
    document.documentElement.classList.toggle("high-contrast", highContrast);
  }, [highContrast]);

  useEffect(() => {
    const onQuotaExceeded = () => setQuotaExceeded(true);
    window.addEventListener("gmp-quota-exceeded", onQuotaExceeded);
    return () => window.removeEventListener("gmp-quota-exceeded", onQuotaExceeded);
  }, []);

  const toggleManualBlock = (edgeId: string) => {
    setManualBlocked((prev) =>
      prev.includes(edgeId) ? prev.filter((id) => id !== edgeId) : [...prev, edgeId]
    );
  };

  const handleExplainZoneClick = useCallback((zoneId: string) => {
    setSelectedZoneId(zoneId);
    setLiveAnnouncement(`Opened explainability breakdown for zone ${zoneId}.`);
    const panel = document.getElementById("priority-panel");
    if (panel && typeof panel.scrollIntoView === "function") {
      const reduced =
        typeof window !== "undefined" &&
        typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      panel.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
    }
  }, []);

  const priorities = data?.mission.priorities ?? [];
  const activeZone = useMemo(
    () => priorities.find((z) => z.zone_id === selectedZoneId) ?? priorities[0] ?? null,
    [priorities, selectedZoneId]
  );

  const mergedAssignments: ResourceAssignment[] = useMemo(() => {
    if (!data) return [];
    const zoneNameById: Record<string, string> = {};
    for (const p of priorities) {
      zoneNameById[p.zone_id] = p.zone_name;
    }
    return data.mission.assignments.map((a) => {
      const ov = commanderOverrides[a.assignment_id];
      if (!ov) return a;
      const zid = ov.targetZoneId || a.target_zone_id;
      return {
        ...a,
        status: ov.status,
        commander_note: ov.note,
        target_zone_id: zid,
        target_zone_name: zoneNameById[zid] ?? a.target_zone_name,
      };
    });
  }, [data, priorities, commanderOverrides]);

  const mergedAuditTrail: AuditEntry[] = useMemo(() => {
    const base = data?.mission.audit_trail ?? [];
    return [...base, ...commanderAuditExtras];
  }, [data, commanderAuditExtras]);

  const maxDetourM = useMemo(() => {
    if (!mergedAssignments.length) return 0;
    return Math.max(...mergedAssignments.map((a) => a.detour_delta_m || 0));
  }, [mergedAssignments]);

  const recordCommanderDecision = (
    assignmentId: string,
    action: "APPROVED" | "REJECTED" | "EDITED",
    note: string,
    targetZoneId?: string
  ) => {
    setCommanderOverrides((prev) => ({
      ...prev,
      [assignmentId]: { status: action, note, targetZoneId },
    }));
    const stepNum = (data?.mission.audit_trail.length ?? 5) + commanderAuditExtras.length + 1;
    setCommanderAuditExtras((prev) => [
      ...prev,
      {
        step_index: stepNum,
        agent_name: "CommanderHumanInTheLoop",
        timestamp_iso: new Date().toISOString().replace(/\.\d+Z$/, "Z"),
        duration_ms: 0,
        mode: "human_override",
        input_summary: `${assignmentId} -> ${action}`,
        output_summary: targetZoneId
          ? `Reassigned to ${targetZoneId} (${action})`
          : `Status updated to ${action}`,
        reasoning: note || `Commander recorded ${action} decision.`,
      },
    ]);
    setLiveAnnouncement(`Commander ${action.toLowerCase()} dispatch ${assignmentId}.`);
    setEditingAssignmentId(null);
  };

  const handlePriorityKeyDown = (e: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key === "ArrowDown" && idx + 1 < priorities.length) {
      e.preventDefault();
      setSelectedZoneId(priorities[idx + 1].zone_id);
    } else if (e.key === "ArrowUp" && idx - 1 >= 0) {
      e.preventDefault();
      setSelectedZoneId(priorities[idx - 1].zone_id);
    }
  };

  const surfaceCls = highContrast
    ? "bg-black border-white text-white"
    : "bg-white border-slate-200 text-slate-900";
  const mutedCls = highContrast ? "text-yellow-300" : "text-slate-600";
  const subBorderCls = highContrast ? "border-slate-700" : "border-slate-200/80";

  return (
    <div className={highContrast ? "min-h-screen bg-black text-white" : "min-h-screen bg-slate-50 text-slate-900"}>
      {quotaExceeded && (
        <div className="sticky top-0 z-50 border-b border-amber-200 bg-amber-50 px-4 py-2.5 text-center text-xs text-amber-900 shadow-sm md:text-sm">
          <span>
            Google Maps Platform quota reached. If you are the app owner, visit{" "}
            <a
              href="https://developers.google.com/maps/ai/ai-studio?utm_campaign=gmp_mcp_codeassist_v1_aistudio#quota_exceeded_errors"
              target="_blank"
              rel="noopener noreferrer"
              className="font-semibold text-amber-950 underline hover:text-amber-800"
            >
              maps developer site
            </a>{" "}
            or switch back to Offline Vector (MapLibre) mode on the operational map.
          </span>
        </div>
      )}

      <a
        href="#main-workspace"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-sky-700 focus:px-4 focus:py-2 focus:text-white"
      >
        Skip to main content
      </a>

      {/* Top Navigation */}
      <header
        className={`flex items-center justify-between gap-6 border-b px-6 py-3.5 ${
          highContrast ? "border-white bg-black" : "border-slate-200 bg-white"
        }`}
      >
        <a href="#main-workspace" className="shrink-0 whitespace-nowrap text-lg font-bold tracking-tight">
          ResQ-Sight
        </a>

        <nav aria-label="Primary sections" className="hidden items-center gap-5 text-sm font-medium md:flex">
          <a href="#tactical-map" className={`shrink-0 whitespace-nowrap hover:underline ${mutedCls}`}>
            Tactical Map
          </a>
          <a href="#priority-panel" className={`shrink-0 whitespace-nowrap hover:underline ${mutedCls}`}>
            Explainability
          </a>
          <a href="#dispatch-section" className={`shrink-0 whitespace-nowrap hover:underline ${mutedCls}`}>
            Dispatches &amp; Video
          </a>
          <a href="#audit-accuracy" className={`shrink-0 whitespace-nowrap hover:underline ${mutedCls}`}>
            Agents &amp; Georef Stress
          </a>
          <a href="#sensors-provenance" className={`shrink-0 whitespace-nowrap hover:underline ${mutedCls}`}>
            SAR &amp; Provenance
          </a>
          <a href="#accessible-table" className={`shrink-0 whitespace-nowrap hover:underline ${mutedCls}`}>
            Data Table
          </a>
        </nav>

        <div className="shrink-0">
          <button
            type="button"
            onClick={() => setHighContrast((v) => !v)}
            aria-pressed={highContrast}
            className={`inline-flex shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-md border px-4 py-2 text-xs font-semibold ${
              highContrast
                ? "border-yellow-300 bg-yellow-300 text-black"
                : "border-slate-300 bg-slate-900 text-white hover:bg-slate-800"
            }`}
          >
            <Eye className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{highContrast ? "Standard Contrast" : "High Contrast"}</span>
          </button>
        </div>
      </header>

      <main id="main-workspace" className="mx-auto max-w-[1400px] space-y-5 px-6 py-5">
        <div className="sr-only" aria-live="polite">
          {liveAnnouncement}
        </div>

        {/* First-Screen Headline Mission Impact KPI Strip */}
        {data && (
          <section
            aria-label="Mission impact highlights"
            className={`grid grid-cols-1 gap-3 rounded-lg border p-3.5 sm:grid-cols-2 lg:grid-cols-4 ${
              highContrast ? "border-yellow-300 bg-black" : "border-sky-200 bg-sky-50/70"
            }`}
          >
            <div className="border-r-0 pr-2 sm:border-r sm:border-slate-300/60">
              <div className={`text-[11px] font-semibold uppercase tracking-wide ${mutedCls}`}>
                Top Risk &amp; Exposed Population
              </div>
              <div className="mt-0.5 text-sm font-bold tabular-nums">
                {priorities[0]?.zone_id ?? "ZONE-C2"} ({priorities[0]?.priority_score.toFixed(1)}/100) ·{" "}
                {data.mission.optimization_summary?.optimal_people_served ?? 1720} pax covered
              </div>
            </div>

            <div className="border-r-0 pr-2 lg:border-r lg:border-slate-300/60">
              <div className={`text-[11px] font-semibold uppercase tracking-wide ${mutedCls}`}>
                Hazard Cuts &amp; Verified Detour
              </div>
              <div className="mt-0.5 text-sm font-bold tabular-nums">
                {data.mission.blocked_edges.length} road cuts · +{maxDetourM.toFixed(0)} m max safe detour
              </div>
            </div>

            <div className="border-r-0 pr-2 sm:border-r sm:border-slate-300/60">
              <div className={`text-[11px] font-semibold uppercase tracking-wide ${mutedCls}`}>
                Hungarian vs. Greedy Dispatch
              </div>
              <div className="mt-0.5 text-sm font-bold tabular-nums">
                {data.mission.optimization_summary
                  ? `${data.mission.optimization_summary.optimal_total_eta_min.toFixed(2)}m vs ${data.mission.optimization_summary.greedy_total_eta_min.toFixed(2)}m (-${data.mission.optimization_summary.eta_saved_min.toFixed(2)}m)`
                  : "Optimal matching active"}
              </div>
            </div>

            <div>
              <div className={`text-[11px] font-semibold uppercase tracking-wide ${mutedCls}`}>
                Georef Noise-Stress &amp; 95% Capture
              </div>
              <div className="mt-0.5 text-sm font-bold tabular-nums">
                {data.georef_accuracy.noise_stress
                  ? `${data.georef_accuracy.noise_stress.mean_error_m.toFixed(2)} m stress (<10m) · ${data.georef_accuracy.noise_stress.containment_95_pct.toFixed(1)}% hit`
                  : `${data.georef_accuracy.summary.mean_error_m.toFixed(2)} m nominal`}
              </div>
            </div>
          </section>
        )}

        {/* Incident Summary, Artifact Downloads & What-If Simulator */}
        <section aria-labelledby="sim-heading" className={`rounded-lg border p-4 ${surfaceCls}`}>
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200/70 pb-3">
            <div>
              <h1 id="sim-heading" className="text-xl font-bold tracking-tight">
                {data ? data.mission.incident_name : "Loading Disaster Assessment..."}
              </h1>
              <p className={`mt-0.5 text-xs tabular-nums ${mutedCls}`}>
                {data
                  ? `${data.mission.incident_id} · ${data.mission.hours_since_onset}h since onset · ${data.mission.telemetry.model_name} · ${data.mission.telemetry.fps} FPS · ${data.mission.telemetry.peak_memory_mb} MB`
                  : "Initializing multi-agent pipeline"}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowDemoScript((v) => !v)}
                aria-expanded={showDemoScript}
                className={`inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-md border px-3 py-1.5 text-xs font-semibold ${
                  highContrast
                    ? "border-yellow-300 text-yellow-300"
                    : "border-sky-700 text-sky-800 hover:bg-sky-50"
                }`}
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{showDemoScript ? "Hide 90s Demo Script" : "90s Demo Script"}</span>
              </button>
              <a
                href="/api/exports/annotated_uav_demo.mp4?download=1"
                className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-3 py-1.5 text-xs font-semibold ${
                  highContrast ? "border-white text-white" : "border-slate-300 text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>UAV Video MP4</span>
              </a>
              <a
                href="/api/exports/detections.geojson"
                className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-3 py-1.5 text-xs font-semibold ${
                  highContrast ? "border-white text-white" : "border-slate-300 text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>GeoJSON</span>
              </a>
              <a
                href="/api/exports/detections.csv"
                className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-3 py-1.5 text-xs font-semibold ${
                  highContrast ? "border-white text-white" : "border-slate-300 text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Detections CSV</span>
              </a>
              <a
                href="/api/exports/georef_accuracy_report.csv"
                className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-3 py-1.5 text-xs font-semibold ${
                  highContrast ? "border-white text-white" : "border-slate-300 text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Accuracy CSV</span>
              </a>
            </div>
          </div>

          {showDemoScript && (
            <div
              className={`mt-3 rounded-md border p-3 text-xs ${
                highContrast ? "border-yellow-300 bg-slate-950" : "border-sky-200 bg-sky-50/60"
              }`}
            >
              <div className="mb-1.5 font-bold">90-Second Judge Walkthrough (Live Reproducible Flow)</div>
              <ol className="space-y-1">
                {DEMO_SCRIPT_STEPS.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            </div>
          )}

          <div className="mt-3 grid grid-cols-1 gap-4 md:grid-cols-3">
            <div className="flex flex-col gap-1.5">
              <label htmlFor="teams-range" className="flex items-center gap-2 text-xs font-semibold">
                <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                <span>What-If Available Units: </span>
                <span className="font-mono tabular-nums">{teamsCount} / 6</span>
              </label>
              <input
                id="teams-range"
                type="range"
                min={1}
                max={6}
                value={teamsCount}
                onChange={(e) => setTeamsCount(Number(e.target.value))}
                className="w-full cursor-pointer accent-sky-700"
              />
            </div>

            <div className="flex flex-col justify-center gap-1">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold">
                <input
                  type="checkbox"
                  checked={edgeMode}
                  onChange={(e) => setEdgeMode(e.target.checked)}
                  className="h-4 w-4 accent-sky-700"
                />
                <span>Jetson Edge Mode (EDGE_MODE=1 · YOLO Nano · 640px)</span>
              </label>
              <p className={`text-xs ${mutedCls}`}>
                Reduces resolution and frame sampling rate for embedded GPU deployment.
              </p>
            </div>

            <fieldset className="flex flex-col gap-1">
              <legend className="text-xs font-semibold">Simulate Additional Road Closures:</legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                {ROAD_SIM_OPTIONS.map((opt) => (
                  <label key={opt.edgeId} className="inline-flex cursor-pointer items-center gap-1.5 text-xs">
                    <input
                      type="checkbox"
                      checked={manualBlocked.includes(opt.edgeId)}
                      onChange={() => toggleManualBlock(opt.edgeId)}
                      className="h-3.5 w-3.5 accent-sky-700"
                    />
                    <span>{opt.edgeId}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          </div>
        </section>

        {error && (
          <div role="alert" className="rounded-lg border border-red-400 bg-red-50 p-4 text-sm text-red-900">
            Error running ResQ-Sight pipeline: {error}
          </div>
        )}

        {/* Map + Explainable Priority Ranking */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section
            id="tactical-map"
            className={`rounded-lg border p-4 lg:col-span-7 ${surfaceCls}`}
            aria-labelledby="map-title"
          >
            <div className="mb-3">
              <h2 id="map-title" className="text-base font-bold">
                Tamil Nadu Operational Map (MapLibre + OpenStreetMap) &amp; 95% Uncertainty Circles
              </h2>
              <p className={`text-xs ${mutedCls}`}>
                Offline-capable MapLibre GL default scoped to Tamil Nadu, India · Dashed lines = blocked/baseline roads; solid lines = hazard-aware reroutes.
              </p>
            </div>

            {data ? (
              <OperationalMap
                center={data.scene.region_center}
                features={data.detections.geojson.features}
                assignments={mergedAssignments}
                blockedEdges={data.mission.blocked_edges}
                nodes={data.scene.road_network.nodes}
                edges={data.scene.road_network.edges}
                facilities={data.scene.facilities}
                zones={data.scene.zones}
                priorities={priorities}
                layerFilter={layerFilter}
                onLayerFilterChange={setLayerFilter}
                highContrast={highContrast}
                selectedZoneId={selectedZoneId}
                onSelectZone={setSelectedZoneId}
                selectedDetectionId={selectedDetectionId}
                onSelectDetection={setSelectedDetectionId}
                onExplainZoneClick={handleExplainZoneClick}
              />
            ) : (
              <div className="flex h-[460px] items-center justify-center rounded-md border border-slate-200 text-sm">
                Loading map layers...
              </div>
            )}

            <p className={`mt-2 text-xs ${mutedCls}`}>{data?.mission.image_summary.narrative_summary}</p>
          </section>

          <aside
            id="priority-panel"
            className={`rounded-lg border p-4 lg:col-span-5 ${surfaceCls}`}
            aria-labelledby="prio-title"
          >
            <h2 id="prio-title" className="text-base font-bold">
              Priority Ranking &amp; &ldquo;Why This Zone?&rdquo;
            </h2>
            <p className={`mb-3 text-xs ${mutedCls}`}>
              Use Arrow Up/Down or click any zone to inspect each formula term&rsquo;s exact contribution.
            </p>

            <div role="listbox" aria-label="Prioritized disaster zones" className="space-y-2">
              {priorities.map((zp, idx) => {
                const selected = activeZone?.zone_id === zp.zone_id;
                return (
                  <button
                    key={zp.zone_id}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    onClick={() => setSelectedZoneId(zp.zone_id)}
                    onKeyDown={(e) => handlePriorityKeyDown(e, idx)}
                    className={`flex w-full cursor-pointer items-center justify-between rounded-md border px-3 py-2.5 text-left text-sm transition-colors ${
                      selected
                        ? highContrast
                          ? "border-yellow-300 bg-yellow-300/15"
                          : "border-sky-700 bg-sky-50"
                        : highContrast
                          ? "border-slate-700 hover:border-white"
                          : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <div className="min-w-0 pr-2">
                      <div className="truncate font-semibold">
                        #{zp.rank} {zp.priority_icon} {zp.priority_level} · {zp.zone_name}
                      </div>
                      <div className={`text-xs tabular-nums ${mutedCls}`}>Zone {zp.zone_id}</div>
                    </div>
                    <div className="shrink-0 font-mono text-sm font-bold tabular-nums">
                      {zp.priority_score.toFixed(1)}/100
                    </div>
                  </button>
                );
              })}
            </div>

            {activeZone && (
              <div className="mt-4 border-t border-slate-200/70 pt-3" aria-live="polite">
                <h3 className="text-sm font-bold">
                  Why {activeZone.zone_name}? ({activeZone.priority_score.toFixed(1)}/100)
                </h3>
                <p className={`mt-1 text-xs leading-relaxed ${mutedCls}`}>{activeZone.explanation}</p>

                <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-xs tabular-nums">
                  <div className="flex justify-between border-b border-slate-200/60 pb-1">
                    <dt>Damage Severity</dt>
                    <dd className="font-mono font-semibold">{activeZone.breakdown.damage_severity_term.toFixed(2)}</dd>
                  </div>
                  <div className="flex justify-between border-b border-slate-200/60 pb-1">
                    <dt>People at Risk</dt>
                    <dd className="font-mono font-semibold">{activeZone.breakdown.people_at_risk_term.toFixed(2)}</dd>
                  </div>
                  <div className="flex justify-between border-b border-slate-200/60 pb-1">
                    <dt>Vulnerability</dt>
                    <dd className="font-mono font-semibold">{activeZone.breakdown.vulnerability_term.toFixed(2)}</dd>
                  </div>
                  <div className="flex justify-between border-b border-slate-200/60 pb-1">
                    <dt>Inaccessibility</dt>
                    <dd className="font-mono font-semibold">{activeZone.breakdown.inaccessibility_term.toFixed(2)}</dd>
                  </div>
                  <div className="flex justify-between border-b border-slate-200/60 pb-1">
                    <dt>Time Urgency</dt>
                    <dd className="font-mono font-semibold">+{activeZone.breakdown.time_factor_points.toFixed(1)} pts</dd>
                  </div>
                  <div className="flex justify-between border-b border-slate-200/60 pb-1">
                    <dt>Uncertainty Buffer</dt>
                    <dd className="font-mono font-semibold">
                      +{activeZone.breakdown.uncertainty_caution_points.toFixed(1)} pts
                    </dd>
                  </div>
                </dl>
              </div>
            )}
          </aside>
        </div>

        {/* Resource Dispatches (Hungarian vs Greedy) + Real MP4 Video & Annotated Frames */}
        <div id="dispatch-section" className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className={`rounded-lg border p-4 lg:col-span-6 ${surfaceCls}`} aria-labelledby="dispatch-title">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h2 id="dispatch-title" className="text-base font-bold">
                Hungarian Resource Dispatches &amp; Commander Review
              </h2>
              <span className={`text-xs tabular-nums ${mutedCls}`}>
                {loading ? "Updating..." : `${mergedAssignments.length} active dispatches`}
              </span>
            </div>

            {data?.mission.optimization_summary && (
              <div
                className={`mb-3 rounded-md border px-3 py-2 text-xs ${
                  highContrast ? "border-yellow-300 bg-slate-950" : "border-emerald-200 bg-emerald-50/70"
                }`}
              >
                <div className="font-bold">
                  {data.mission.optimization_summary.method}:{" "}
                  <span className="font-mono">
                    {data.mission.optimization_summary.optimal_total_eta_min.toFixed(2)} min vs{" "}
                    {data.mission.optimization_summary.greedy_total_eta_min.toFixed(2)} min greedy
                  </span>
                </div>
                <p className={`mt-0.5 ${mutedCls}`}>{data.mission.optimization_summary.summary_note}</p>
              </div>
            )}

            <div className="space-y-3">
              {mergedAssignments.map((a) => (
                <article key={a.assignment_id} className={`rounded-md border p-3 ${subBorderCls}`}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <div className="text-sm font-bold">
                      {a.assignment_id} · {a.resource_name}
                    </div>
                    <div className="font-mono text-xs font-semibold tabular-nums">Status: {a.status}</div>
                  </div>
                  <div className={`mt-1 flex flex-wrap items-center gap-2 text-xs tabular-nums ${mutedCls}`}>
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3 w-3" aria-hidden="true" />
                      {a.target_zone_name}
                    </span>
                    <span aria-hidden="true">&middot;</span>
                    <span>ETA {a.eta_minutes} min</span>
                    <span aria-hidden="true">&middot;</span>
                    <span>{a.distance_m} m</span>
                    {a.rerouted_around_blocks && (
                      <>
                        <span aria-hidden="true">&middot;</span>
                        <span>Rerouted (+{a.detour_delta_m} m)</span>
                      </>
                    )}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed">{a.rationale}</p>
                  {a.commander_note && (
                    <p className={`mt-1 text-xs font-medium ${mutedCls}`}>Commander log: {a.commander_note}</p>
                  )}

                  {editingAssignmentId === a.assignment_id ? (
                    <div className="mt-2.5 space-y-2 border-t border-slate-200/70 pt-2">
                      <div className="flex flex-wrap gap-2">
                        <label className="sr-only" htmlFor={`zone-select-${a.assignment_id}`}>
                          Reassign target zone
                        </label>
                        <select
                          id={`zone-select-${a.assignment_id}`}
                          value={editZoneSelection}
                          onChange={(e) => setEditZoneSelection(e.target.value)}
                          className="rounded border border-slate-300 bg-transparent px-2 py-1 text-xs"
                        >
                          {priorities.map((zp) => (
                            <option key={zp.zone_id} value={zp.zone_id} className="text-slate-900">
                              {zp.zone_name}
                            </option>
                          ))}
                        </select>
                        <input
                          type="text"
                          value={editNoteText}
                          onChange={(e) => setEditNoteText(e.target.value)}
                          placeholder="Commander override reason..."
                          aria-label="Commander override note"
                          className="flex-1 rounded border border-slate-300 bg-transparent px-2 py-1 text-xs"
                        />
                      </div>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            recordCommanderDecision(
                              a.assignment_id,
                              "EDITED",
                              editNoteText || "Reassigned target zone",
                              editZoneSelection
                            )
                          }
                          className="cursor-pointer rounded bg-sky-700 px-3 py-1.5 text-xs font-semibold text-white"
                        >
                          Save Override
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingAssignmentId(null)}
                          className="cursor-pointer rounded border border-slate-300 px-3 py-1.5 text-xs font-semibold"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          recordCommanderDecision(a.assignment_id, "APPROVED", "Approved for immediate dispatch")
                        }
                        className={`inline-flex cursor-pointer items-center gap-1 rounded border px-3 py-1.5 text-xs font-semibold ${
                          highContrast
                            ? "border-emerald-300 text-emerald-300"
                            : "border-emerald-700 text-emerald-800 hover:bg-emerald-50"
                        }`}
                      >
                        <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Approve</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          recordCommanderDecision(a.assignment_id, "REJECTED", "Held by incident commander")
                        }
                        className={`cursor-pointer rounded border px-3 py-1.5 text-xs font-semibold ${
                          highContrast
                            ? "border-rose-300 text-rose-300"
                            : "border-red-700 text-red-700 hover:bg-red-50"
                        }`}
                      >
                        Reject
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingAssignmentId(a.assignment_id);
                          setEditZoneSelection(a.target_zone_id);
                          setEditNoteText("");
                        }}
                        className="cursor-pointer rounded border border-slate-300 px-3 py-1.5 text-xs font-semibold hover:bg-slate-100"
                      >
                        Edit Target
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          </section>

          <section
            className={`rounded-lg border p-4 lg:col-span-6 ${surfaceCls}`}
            aria-labelledby="frames-alerts-title"
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 id="frames-alerts-title" className="flex items-center gap-2 text-base font-bold">
                <Film className="h-4 w-4" aria-hidden="true" />
                <span>Annotated UAV Video &amp; Field Alerts</span>
              </h2>
              <div className="flex items-center gap-2">
                <div className="flex items-center gap-1 rounded-md border border-slate-300 p-1" role="group" aria-label="UAV media view selector">
                  <button
                    type="button"
                    onClick={() => setMediaTab("video")}
                    aria-pressed={mediaTab === "video"}
                    className={`cursor-pointer rounded px-2.5 py-1 text-xs font-semibold ${
                      mediaTab === "video"
                        ? highContrast
                          ? "bg-yellow-300 text-black"
                          : "bg-slate-900 text-white"
                        : mutedCls
                    }`}
                  >
                    MP4 Video
                  </button>
                  <button
                    type="button"
                    onClick={() => setMediaTab("frames")}
                    aria-pressed={mediaTab === "frames"}
                    className={`cursor-pointer rounded px-2.5 py-1 text-xs font-semibold ${
                      mediaTab === "frames"
                        ? highContrast
                          ? "bg-yellow-300 text-black"
                          : "bg-slate-900 text-white"
                        : mutedCls
                    }`}
                  >
                    SVG Frames
                  </button>
                </div>

                {mediaTab === "frames" && (
                  <select
                    aria-label="Select annotated UAV frame"
                    value={selectedFrameIdx}
                    onChange={(e) => setSelectedFrameIdx(Number(e.target.value))}
                    className="rounded border border-slate-300 bg-transparent px-2 py-1 text-xs"
                  >
                    {(data?.detections.annotated_frames ?? []).map((fr, idx) => (
                      <option key={fr.frame_id} value={idx} className="text-slate-900">
                        {fr.frame_id}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </div>

            {mediaTab === "video" ? (
              <div className="space-y-2">
                {data?.detections.annotated_video ? (
                  <video
                    controls
                    preload="metadata"
                    className="aspect-video w-full rounded-md border border-slate-300 bg-slate-950"
                    src={`/api/exports/${data.detections.annotated_video}?inline=1`}
                  >
                    Your browser cannot play inline MP4 video.{" "}
                    <a href={`/api/exports/${data.detections.annotated_video}?download=1`}>Download the annotated MP4</a>.
                  </video>
                ) : (
                  <div className="flex aspect-video items-center justify-center rounded-md border border-slate-200 text-xs">
                    Annotated MP4 video will appear once pipeline completes.
                  </div>
                )}
                <p className={`text-xs ${mutedCls}`}>
                  H.264 MP4 (960x540) rendered with live bounding boxes, class confidence, ±95% error bounds, and Priority HUD.
                </p>
              </div>
            ) : (
              data?.detections.annotated_frames[selectedFrameIdx] && (
                <div
                  className="overflow-hidden rounded-md border border-slate-300 [&_svg]:h-auto [&_svg]:w-full"
                  // SVG generated strictly by internal Python detector renderer
                  dangerouslySetInnerHTML={{
                    __html: data.detections.annotated_frames[selectedFrameIdx].svg,
                  }}
                />
              )
            )}

            <div className="mt-4 border-t border-slate-200/70 pt-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <h3 className="text-sm font-bold">Multilingual SMS Alerts (&le;160 chars)</h3>
                <select
                  aria-label="Select alert language"
                  value={alertLang}
                  onChange={(e) => setAlertLang(e.target.value)}
                  className="rounded border border-slate-300 bg-transparent px-2 py-1 text-xs"
                >
                  <option value="en" className="text-slate-900">English (EN)</option>
                  <option value="ta" className="text-slate-900">Tamil (TA)</option>
                  <option value="hi" className="text-slate-900">Hindi (HI)</option>
                  <option value="es" className="text-slate-900">Spanish (ES)</option>
                </select>
              </div>
              <div className="space-y-2">
                {(data?.mission.alerts[alertLang] ?? []).map((msg) => (
                  <div key={msg.zone_id} className={`rounded border px-3 py-2 text-xs ${subBorderCls}`}>
                    <div className={`mb-0.5 flex justify-between font-mono ${mutedCls}`}>
                      <span>{msg.zone_id}</span>
                      <span className="tabular-nums">{msg.char_count}/160 chars</span>
                    </div>
                    <p>{msg.text}</p>
                  </div>
                ))}
              </div>
            </div>
          </section>
        </div>

        {/* Agent Governance (Disagreement Recovery + Deterministic vs Gemini) & Georef Noise-Stress */}
        <div id="audit-accuracy" className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className={`rounded-lg border p-4 lg:col-span-6 ${surfaceCls}`} aria-labelledby="audit-title">
            <h2 id="audit-title" className="mb-3 text-base font-bold">
              Multi-Agent Governance, Disagreement Recovery &amp; Audit
            </h2>

            {data?.mission.agent_disagreement && (
              <div
                className={`mb-3 rounded-md border p-3 text-xs ${
                  highContrast ? "border-yellow-300 bg-slate-950" : "border-amber-300 bg-amber-50/70"
                }`}
              >
                <div className="flex items-center gap-1.5 font-bold">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>
                    Agent Conflict Resolution: {data.mission.agent_disagreement.flagging_agent} (
                    {data.mission.agent_disagreement.final_status})
                  </span>
                </div>
                <p className="mt-1">{data.mission.agent_disagreement.issue_detected}</p>
                <p className={`mt-1 font-medium ${mutedCls}`}>{data.mission.agent_disagreement.recovery_action}</p>
              </div>
            )}

            {data?.mission.llm_comparison && (
              <div className={`mb-3 rounded-md border p-3 text-xs ${subBorderCls}`}>
                <div className="mb-1.5 font-bold">
                  Deterministic vs. Gemini Synthesis (#1 {data.mission.llm_comparison.zone_name})
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <div className={`rounded border p-2 ${subBorderCls}`}>
                    <div className={`font-mono text-[11px] font-semibold ${mutedCls}`}>Deterministic Rule Engine</div>
                    <p className="mt-1 leading-relaxed">{data.mission.llm_comparison.deterministic_output}</p>
                  </div>
                  <div className={`rounded border p-2 ${subBorderCls}`}>
                    <div className={`font-mono text-[11px] font-semibold ${mutedCls}`}>
                      Gemini Operational Brief ({data.mission.llm_comparison.gemini_mode})
                    </div>
                    <p className="mt-1 leading-relaxed">{data.mission.llm_comparison.gemini_output}</p>
                  </div>
                </div>
              </div>
            )}

            <ol className="space-y-2.5">
              {mergedAuditTrail.map((entry) => (
                <li key={`${entry.step_index}-${entry.agent_name}`} className={`rounded-md border p-3 text-xs ${subBorderCls}`}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-bold">
                      {entry.step_index}. {entry.agent_name}
                    </span>
                    <span className={`font-mono tabular-nums ${mutedCls}`}>
                      {entry.duration_ms.toFixed(1)} ms &middot; {entry.mode}
                    </span>
                  </div>
                  <div className={`mt-1 ${mutedCls}`}>
                    Input: {entry.input_summary} &rarr; Output: {entry.output_summary}
                  </div>
                  <p className="mt-1 leading-relaxed">{entry.reasoning}</p>
                </li>
              ))}
            </ol>
          </section>

          <section className={`rounded-lg border p-4 lg:col-span-6 ${surfaceCls}`} aria-labelledby="acc-title">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="acc-title" className="text-base font-bold">
                Georeferencing Calibration &amp; GNSS/IMU Noise-Stress Test
              </h2>
              {data && (
                <span className="font-mono text-xs font-bold tabular-nums">
                  {data.georef_accuracy.summary.meets_target ? "PASS [OK]" : "FAIL [!]"} &middot; Stress{" "}
                  {data.georef_accuracy.noise_stress?.mean_error_m.toFixed(2) ??
                    data.georef_accuracy.summary.mean_error_m.toFixed(2)}{" "}
                  m (&le;10 m)
                </span>
              )}
            </div>

            {data && (
              <>
                <div className="mb-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className={`rounded-md border p-3 text-xs ${subBorderCls}`}>
                    <div className={`font-semibold uppercase tracking-wide ${mutedCls}`}>
                      Nominal Simulated Flight (12 GCPs)
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-2 tabular-nums">
                      <div>
                        <dt className={mutedCls}>Mean Error</dt>
                        <dd className="font-mono text-sm font-bold">
                          {data.georef_accuracy.summary.mean_error_m.toFixed(2)} m
                        </dd>
                      </div>
                      <div>
                        <dt className={mutedCls}>CE90</dt>
                        <dd className="font-mono text-sm font-bold">{data.georef_accuracy.summary.ce90_m.toFixed(2)} m</dd>
                      </div>
                      <div>
                        <dt className={mutedCls}>RMSE</dt>
                        <dd className="font-mono text-sm font-bold">{data.georef_accuracy.summary.rmse_m.toFixed(2)} m</dd>
                      </div>
                      <div>
                        <dt className={mutedCls}>95% Circle Hit</dt>
                        <dd className="font-mono text-sm font-bold">
                          {data.georef_accuracy.summary.containment_95_pct.toFixed(0)}%
                        </dd>
                      </div>
                    </dl>
                  </div>

                  {data.georef_accuracy.noise_stress && (
                    <div
                      className={`rounded-md border p-3 text-xs ${
                        highContrast ? "border-yellow-300 bg-slate-950" : "border-sky-200 bg-sky-50/50"
                      }`}
                    >
                      <div className="font-semibold uppercase tracking-wide">
                        Monte Carlo Stress ({data.georef_accuracy.noise_stress.total_observations} obs)
                      </div>
                      <p className={`mt-0.5 text-[11px] ${mutedCls}`}>
                        GNSS &sigma;={data.georef_accuracy.noise_stress.gnss_sigma_m}m · Alt &sigma;=
                        {data.georef_accuracy.noise_stress.altitude_sigma_m}m · IMU &sigma;=
                        {data.georef_accuracy.noise_stress.attitude_sigma_deg}&deg;
                      </p>
                      <dl className="mt-2 grid grid-cols-2 gap-2 tabular-nums">
                        <div>
                          <dt className={mutedCls}>Stress Mean</dt>
                          <dd className="font-mono text-sm font-bold">
                            {data.georef_accuracy.noise_stress.mean_error_m.toFixed(2)} m
                          </dd>
                        </div>
                        <div>
                          <dt className={mutedCls}>Stress CE90</dt>
                          <dd className="font-mono text-sm font-bold">
                            {data.georef_accuracy.noise_stress.ce90_m.toFixed(2)} m
                          </dd>
                        </div>
                        <div>
                          <dt className={mutedCls}>Stress RMSE</dt>
                          <dd className="font-mono text-sm font-bold">
                            {data.georef_accuracy.noise_stress.rmse_m.toFixed(2)} m
                          </dd>
                        </div>
                        <div>
                          <dt className={mutedCls}>95% Empirical Hit</dt>
                          <dd className="font-mono text-sm font-bold">
                            {data.georef_accuracy.noise_stress.containment_95_pct.toFixed(1)}%
                          </dd>
                        </div>
                      </dl>
                    </div>
                  )}
                </div>

                <div
                  className="space-y-2"
                  role="img"
                  aria-label="Bar chart of Ground Control Point positional errors compared to 10 meter target"
                >
                  {data.georef_accuracy.points.map((pt) => {
                    const pct = Math.min(100, (pt.error_m / data.georef_accuracy.summary.target_error_m) * 100);
                    return (
                      <div key={pt.gcp_id} className="grid grid-cols-[72px_1fr_64px] items-center gap-2 text-xs tabular-nums">
                        <span className="font-mono">{pt.gcp_id}</span>
                        <div className="h-3 overflow-hidden rounded bg-slate-200 dark:bg-slate-800">
                          <div
                            className={`h-full ${
                              pt.within_target_10m
                                ? highContrast
                                  ? "bg-yellow-300"
                                  : "bg-sky-700"
                                : "bg-red-600"
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="text-right font-mono">{pt.error_m.toFixed(2)} m</span>
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </section>
        </div>

        {/* Multi-Sensor SAR + Vision/Edge Benchmarks + Honest Data Provenance */}
        <div id="sensors-provenance" className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className={`rounded-lg border p-4 lg:col-span-7 ${surfaceCls}`} aria-labelledby="sensors-title">
            <h2 id="sensors-title" className="mb-3 flex items-center gap-2 text-base font-bold">
              <Radio className="h-4 w-4" aria-hidden="true" />
              <span>Multi-Sensor SAR Flood Detection &amp; YOLO Edge Benchmarks</span>
            </h2>

            {/* SAR VV Backscatter Table */}
            {data?.detections.sar_change_zones && (
              <div className="mb-4">
                <h3 className="mb-1.5 text-xs font-bold uppercase tracking-wide">
                  C-Band SAR (VV dB) &amp; Optical Change Detection
                </h3>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs tabular-nums">
                    <thead>
                      <tr className="border-b border-slate-300">
                        <th scope="col" className="py-1.5 pr-3 font-semibold">Tile</th>
                        <th scope="col" className="py-1.5 pr-3 font-semibold">Zone</th>
                        <th scope="col" className="py-1.5 pr-3 font-semibold">Post VV (dB)</th>
                        <th scope="col" className="py-1.5 pr-3 font-semibold">SAR Drop</th>
                        <th scope="col" className="py-1.5 pr-3 font-semibold">SAR Flood Flag</th>
                        <th scope="col" className="py-1.5 font-semibold">Severity</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.detections.sar_change_zones.map((tile) => (
                        <tr key={tile.tile_id} className="border-b border-slate-200/70">
                          <td className="py-1.5 pr-3 font-mono">{tile.tile_id}</td>
                          <td className="py-1.5 pr-3 font-mono">{tile.zone_id}</td>
                          <td className="py-1.5 pr-3 font-mono">{tile.sar_post_vv_db.toFixed(1)} dB</td>
                          <td className="py-1.5 pr-3 font-mono">{tile.sar_delta_db.toFixed(1)} dB</td>
                          <td className="py-1.5 pr-3 font-semibold">
                            {tile.sar_flood_flagged ? "FLOOD SPECULAR (<= -16 dB)" : "Structural Change"}
                          </td>
                          <td className="py-1.5 font-mono">{tile.severity_score.toFixed(2)}/10</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className={`mt-1.5 text-[11px] ${mutedCls}`}>
                  Hyperspectral (SWIR/VNIR moisture &amp; roof-material bands) is scoped as Phase-2 multi-spectral fusion.
                </p>
              </div>
            )}

            {/* YOLO Pretrained Metrics & Edge Profiles */}
            {data?.detections.benchmarks && (
              <div className="grid grid-cols-1 gap-4 border-t border-slate-200/70 pt-3 md:grid-cols-2">
                <div>
                  <h3 className="mb-1.5 text-xs font-bold uppercase tracking-wide">
                    YOLO Vision Accuracy ({data.detections.benchmarks.model_metrics.dataset})
                  </h3>
                  <div className={`mb-2 text-xs tabular-nums ${mutedCls}`}>
                    Overall P: {(data.detections.benchmarks.model_metrics.overall_precision * 100).toFixed(1)}% · R:{" "}
                    {(data.detections.benchmarks.model_metrics.overall_recall * 100).toFixed(1)}% · mAP@0.5:{" "}
                    {(data.detections.benchmarks.model_metrics.overall_map_50 * 100).toFixed(1)}%
                  </div>
                  <table className="w-full border-collapse text-left text-xs tabular-nums">
                    <thead>
                      <tr className="border-b border-slate-300">
                        <th scope="col" className="py-1 pr-2 font-semibold">Class</th>
                        <th scope="col" className="py-1 pr-2 font-semibold">Prec</th>
                        <th scope="col" className="py-1 pr-2 font-semibold">Recall</th>
                        <th scope="col" className="py-1 font-semibold">mAP@0.5</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.detections.benchmarks.model_metrics.per_class.map((row) => (
                        <tr key={row.class_name} className="border-b border-slate-200/60">
                          <td className="py-1 pr-2">{row.class_name}</td>
                          <td className="py-1 pr-2 font-mono">{(row.precision * 100).toFixed(0)}%</td>
                          <td className="py-1 pr-2 font-mono">{(row.recall * 100).toFixed(0)}%</td>
                          <td className="py-1 font-mono">{(row.map_50 * 100).toFixed(1)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div>
                  <h3 className="mb-1.5 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide">
                    <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Standard vs. Edge / ONNX Profiles</span>
                  </h3>
                  <table className="w-full border-collapse text-left text-xs tabular-nums">
                    <thead>
                      <tr className="border-b border-slate-300">
                        <th scope="col" className="py-1 pr-2 font-semibold">Profile</th>
                        <th scope="col" className="py-1 pr-2 font-semibold">Res</th>
                        <th scope="col" className="py-1 pr-2 font-semibold">FPS</th>
                        <th scope="col" className="py-1 font-semibold">RAM</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.detections.benchmarks.edge_profiles.map((ep) => (
                        <tr key={ep.profile} className="border-b border-slate-200/60">
                          <td className="py-1 pr-2 font-medium">{ep.profile}</td>
                          <td className="py-1 pr-2 font-mono">{ep.resolution}</td>
                          <td className="py-1 pr-2 font-mono">{ep.fps}</td>
                          <td className="py-1 font-mono">{ep.memory_mb} MB</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className={`mt-1.5 text-[11px] ${mutedCls}`}>
                    {data.detections.benchmarks.model_metrics.note}
                  </p>
                </div>
              </div>
            )}
          </section>

          <section className={`rounded-lg border p-4 lg:col-span-5 ${surfaceCls}`} aria-labelledby="prov-title">
            <h2 id="prov-title" className="mb-3 flex items-center gap-2 text-base font-bold">
              <Layers className="h-4 w-4" aria-hidden="true" />
              <span>Data Provenance (Simulated vs. Live-Computed)</span>
            </h2>
            <p className={`mb-3 text-xs ${mutedCls}`}>
              Transparent audit distinguishing synthetic benchmark inputs from live analytical computation and pretrained reference baselines.
            </p>
            <div className="space-y-2.5">
              {(data?.provenance ?? []).map((item) => (
                <div key={item.component} className={`rounded-md border p-2.5 text-xs ${subBorderCls}`}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-bold">{item.component}</span>
                    <span className="font-mono text-[11px] font-semibold uppercase">{item.status}</span>
                  </div>
                  <p className={`mt-1 leading-relaxed ${mutedCls}`}>{item.detail}</p>
                </div>
              ))}
            </div>
          </section>
        </div>

        {/* Accessible Text-Table Alternative */}
        <section id="accessible-table" className={`rounded-lg border p-4 ${surfaceCls}`} aria-labelledby="table-title">
          <h2 id="table-title" className="mb-3 text-base font-bold">
            Accessible Text-Table Alternative: Georeferenced Detections
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs tabular-nums">
              <thead>
                <tr className="border-b border-slate-300">
                  <th scope="col" className="py-2 pr-3 font-semibold">Detection ID</th>
                  <th scope="col" className="py-2 pr-3 font-semibold">Class</th>
                  <th scope="col" className="py-2 pr-3 font-semibold">Confidence</th>
                  <th scope="col" className="py-2 pr-3 font-semibold">Latitude</th>
                  <th scope="col" className="py-2 pr-3 font-semibold">Longitude</th>
                  <th scope="col" className="py-2 pr-3 font-semibold">95% Radius (m)</th>
                  <th scope="col" className="py-2 pr-3 font-semibold">Uncertainty Tier</th>
                  <th scope="col" className="py-2 font-semibold">Source</th>
                </tr>
              </thead>
              <tbody>
                {(data?.detections.geojson.features ?? []).map((feat) => {
                  const p = feat.properties;
                  const [lon, lat] = feat.geometry.coordinates;
                  const isRowSelected = selectedDetectionId === p.detection_id;
                  return (
                    <tr
                      key={p.detection_id}
                      className={`border-b border-slate-200/70 ${
                        isRowSelected ? (highContrast ? "bg-yellow-300/20" : "bg-sky-50") : ""
                      }`}
                    >
                      <td className="py-2 pr-3 font-mono">
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedDetectionId(p.detection_id);
                            setLiveAnnouncement(`Highlighted detection ${p.detection_id} on map.`);
                          }}
                          className="cursor-pointer font-semibold underline hover:text-sky-700"
                        >
                          {p.detection_id}
                        </button>
                      </td>
                      <td className="py-2 pr-3">{p.class.replace("_", " ")}</td>
                      <td className="py-2 pr-3 font-mono">{(p.confidence * 100).toFixed(1)}%</td>
                      <td className="py-2 pr-3 font-mono">{lat.toFixed(6)}</td>
                      <td className="py-2 pr-3 font-mono">{lon.toFixed(6)}</td>
                      <td className="py-2 pr-3 font-mono">&plusmn;{p.confidence_radius_95_m.toFixed(2)} m</td>
                      <td className="py-2 pr-3">{p.uncertainty_tier}</td>
                      <td className="py-2">{p.source_type}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </main>

      <footer
        className={`border-t px-6 py-4 text-center text-xs ${mutedCls} ${
          highContrast ? "border-white" : "border-slate-200"
        }`}
      >
        ResQ-Sight Multi-Agent Disaster Assessment &amp; Response Planning · Tamil Nadu Operational Prototype
      </footer>
    </div>
  );
}
