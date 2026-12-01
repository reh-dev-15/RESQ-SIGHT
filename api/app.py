"""FastAPI application entrypoint with startup model loading, CORS, and route wiring.

Gracefully degrades to a lightweight route registry when `fastapi` is not installed
so unit and integration tests can execute in minimal Python 3.11 environments.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from api.routes_detection import handle_media_upload, run_detection_snapshot
from api.routes_georef import get_georef_accuracy_report, project_pixel_endpoint
from api.routes_planning import run_mission_planning, submit_commander_decision
from api.security import RateLimitExceededError, SecurityValidationError
from config.settings import get_settings
from detection.detector import get_detector
from georef.camera_model import GeorefValidationError
from georef.raycaster import RayHorizonError

try:
    from fastapi import FastAPI, File, HTTPException, Request, UploadFile  # type: ignore[import-not-found]
    from fastapi.middleware.cors import CORSMiddleware  # type: ignore[import-not-found]
    from fastapi.staticfiles import StaticFiles  # type: ignore[import-not-found]
    _HAS_FASTAPI = True
except ImportError:
    FastAPI = None  # type: ignore[assignment,misc]
    _HAS_FASTAPI = False


def create_app() -> Any:
    """Create and configure the FastAPI application (or return None if FastAPI unavailable)."""
    if not _HAS_FASTAPI:
        return None

    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: Any):
        # Load YOLO detector once at startup
        get_detector(settings)
        yield

    application = FastAPI(
        title="ResQ-Sight Disaster Assessment API",
        version="1.0.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @application.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "app": settings.app_name, "edge_mode": settings.edge_mode}

    @application.get("/api/georef/accuracy")
    def georef_accuracy() -> dict[str, Any]:
        return get_georef_accuracy_report()

    @application.post("/api/georef/project")
    def georef_project(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            return project_pixel_endpoint(payload)
        except (GeorefValidationError, RayHorizonError, KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/detections/upload")
    async def upload_media(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        client_ip = request.client.host if request.client else "127.0.0.1"
        raw = await file.read()
        try:
            return handle_media_upload(file.filename or "upload.bin", raw, client_ip=client_ip)
        except RateLimitExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except SecurityValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/api/detections/run")
    def detections_run(edge_mode: bool | None = None) -> dict[str, Any]:
        return run_detection_snapshot(edge_mode=edge_mode)

    @application.post("/api/plan/run")
    def plan_run(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = payload or {}
        try:
            return run_mission_planning(
                edge_mode=body.get("edge_mode"),
                available_teams=body.get("available_teams"),
                blocked_edges=body.get("blocked_edges"),
                use_llm=bool(body.get("use_llm", False)),
            )
        except (GeorefValidationError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/plan/decision")
    def plan_decision(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            return submit_commander_decision(payload)
        except (GeorefValidationError, KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    frontend_dir = settings.base_dir / "frontend"
    if frontend_dir.is_dir():
        application.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")

    return application


app = create_app()
