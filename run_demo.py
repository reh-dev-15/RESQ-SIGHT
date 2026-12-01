"""One-command end-to-end ResQ-Sight demonstration and JSON bridge."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from agents.coordinator import CoordinatorAgent
from api.routes_detection import run_detection_snapshot
from api.routes_georef import get_georef_accuracy_report
from config.settings import get_settings

_EDGE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,16}$")


def build_full_demo_payload(
    edge_mode: bool = False,
    available_teams: int | None = None,
    blocked_edges: set[str] | None = None,
) -> dict[str, Any]:
    """Run georef accuracy benchmark, detection snapshot, and full 5-agent mission plan."""
    settings = get_settings()
    scene_path = settings.data_dir / "geojson" / "sample_disaster_scene.json"
    scene = json.loads(scene_path.read_text(encoding="utf-8"))

    coordinator = CoordinatorAgent(settings=settings, use_llm=False)
    mission = coordinator.run_pipeline(
        scene_path=scene_path,
        edge_mode=edge_mode,
        available_teams_override=available_teams,
        manual_blocked_edge_ids=blocked_edges or set(),
        export_records=True,
    )
    georef_accuracy = get_georef_accuracy_report()
    det_snapshot = run_detection_snapshot(edge_mode=edge_mode)

    return {
        "mission": mission.to_dict(),
        "georef_accuracy": georef_accuracy,
        "detections": det_snapshot,
        "provenance": [
            {"component": "Chennai Adyar-Velachery Flood Scenario & UAV Telemetry", "status": "SIMULATED", "detail": "Synthetic UAV frames, GNSS/IMU poses, and 12 surveyed GCPs for safe reproducible benchmarking."},
            {"component": "3D Raycasting, Covariance Uncertainty & Monte Carlo Stress Test", "status": "LIVE_COMPUTED", "detail": "Analytical ENU/WGS84 ray-plane projection + 40-trial (480 obs) GNSS/IMU error propagation."},
            {"component": "SAR VV Backscatter & Optical Satellite Change Detection", "status": "LIVE_COMPUTED", "detail": "Thresholded on simulated C-band VV dB drop (<= -16 dB, delta <= -3.5 dB) + RGB water index."},
            {"component": "YOLO Vision Metrics (VisDrone / xBD)", "status": "PRETRAINED_REFERENCE", "detail": "Pretrained YOLOv8s/n baseline metrics (mAP@0.5 = 0.795); offline run uses deterministic scene boxes."},
            {"component": "Hungarian Dispatch Optimizer & Dijkstra Hazard Rerouting", "status": "LIVE_COMPUTED", "detail": "Exact bipartite assignment & road-graph shortest paths updated live on every What-If change."},
            {"component": "Google Maps Platform Basemap", "status": "LIVE_API_WITH_OFFLINE_FALLBACK", "detail": "Interactive Google Maps restricted to Tamil Nadu with automatic offline SVG vector grid fallback."},
        ],
        "scene": {
            "region_center": scene["region_center"],
            "facilities": scene["facilities"],
            "zones": scene["zones"],
            "road_network": scene["road_network"],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ResQ-Sight disaster assessment demo.")
    parser.add_argument("--json", action="store_true", help="Output full structured JSON payload.")
    parser.add_argument("--edge", action="store_true", help="Enable EDGE_MODE=1 (YOLO nano, low-res, stride).")
    parser.add_argument("--teams", type=int, default=None, help="Override available response teams (0..20).")
    parser.add_argument("--blocked", type=str, default="", help="Comma-separated road edge IDs to block (e.g. E4,E10).")
    args = parser.parse_args()

    if args.teams is not None and not (0 <= args.teams <= 20):
        raise SystemExit("--teams must be between 0 and 20")

    manual_blocks: set[str] = set()
    if args.blocked.strip():
        for raw_id in args.blocked.split(","):
            tok = raw_id.strip()
            if tok and _EDGE_ID_RE.match(tok):
                manual_blocks.add(tok)

    payload = build_full_demo_payload(
        edge_mode=args.edge,
        available_teams=args.teams,
        blocked_edges=manual_blocks,
    )

    if args.json:
        print(json.dumps(payload))
        return

    mission = payload["mission"]
    acc = payload["georef_accuracy"]["summary"]
    tel = mission["telemetry"]
    print("=" * 72)
    print(f"RESQ-SIGHT MISSION REPORT: {mission['incident_name']} ({mission['incident_id']})")
    print("=" * 72)
    print(
        f"Vision Telemetry : {tel['model_name']} | EDGE_MODE={tel['edge_mode']} | "
        f"{tel['fps']} FPS | {tel['peak_memory_mb']} MB | {tel['total_detections']} detections"
    )
    print(
        f"Georef Accuracy  : Mean {acc['mean_error_m']} m (Target <= {acc['target_error_m']} m: "
        f"{'PASS' if acc['meets_target'] else 'FAIL'}) | RMSE {acc['rmse_m']} m | 95% containment {acc['containment_95_pct']}%"
    )
    print(f"Blocked Roads    : {len(mission['blocked_edges'])} segments cut by hazard/uncertainty buffers")
    print("\nTop Priority Zones:")
    for zp in mission["priorities"]:
        print(f"  #{zp['rank']} {zp['priority_icon']} {zp['priority_level']:<8} {zp['zone_name']} -> {zp['priority_score']}/100")
    print("\nRecommended Dispatches:")
    for d in mission["assignments"]:
        print(
            f"  [{d['assignment_id']}] {d['resource_name']} -> {d['target_zone_name']} "
            f"| ETA {d['eta_minutes']} min | Rerouted={d['rerouted_around_blocks']}"
        )
    print("\nExported Artifacts:")
    print(f"  - data/outputs/{payload['detections']['exports']['geojson']}")
    print(f"  - data/outputs/{payload['detections']['exports']['csv']}")
    print(f"  - data/outputs/{payload['georef_accuracy']['csv_report_path']}")


if __name__ == "__main__":
    main()
