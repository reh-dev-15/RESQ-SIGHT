"""Security guards: rate limiting, upload validation, path-traversal shields, and input checks."""

from __future__ import annotations

import threading
import time
from pathlib import Path

ALLOWED_UPLOAD_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".mp4", ".json", ".geojson"})

_MAGIC_SIGNATURES = {
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
}


class SecurityValidationError(ValueError):
    """Raised when an API payload, upload, or filename fails security validation."""


class RateLimitExceededError(RuntimeError):
    """Raised when a client exceeds the configured per-minute request quota."""


class TokenBucketRateLimiter:
    """Thread-safe per-client token bucket rate limiter."""

    def __init__(self, requests_per_minute: int = 30) -> None:
        self.capacity = max(1, requests_per_minute)
        self.refill_per_sec = self.capacity / 60.0
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def check_allowed(self, client_key: str) -> None:
        now = time.monotonic()
        with self._lock:
            tokens, last_ts = self._buckets.get(client_key, (float(self.capacity), now))
            elapsed = max(0.0, now - last_ts)
            tokens = min(float(self.capacity), tokens + elapsed * self.refill_per_sec)
            if tokens < 1.0:
                self._buckets[client_key] = (tokens, now)
                raise RateLimitExceededError(
                    f"Rate limit exceeded for {client_key} (limit {self.capacity}/min)"
                )
            self._buckets[client_key] = (tokens - 1.0, now)


def sanitize_filename(raw_name: str) -> str:
    """Strip directory components and reject dangerous filenames."""
    base = Path(raw_name).name.strip()
    if not base or base in {".", ".."} or "/" in base or "\\" in base or "\x00" in base:
        raise SecurityValidationError(f"Invalid filename: {raw_name!r}")
    return base


def resolve_safe_path(base_dir: Path, raw_name: str) -> Path:
    """Resolve a filename strictly inside base_dir without path traversal."""
    safe_name = sanitize_filename(raw_name)
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / safe_name).resolve()
    if candidate.parent != base_resolved:
        raise SecurityValidationError("Path traversal attempt blocked")
    return candidate


def validate_upload_bytes(filename: str, data: bytes, max_bytes: int) -> str:
    """Validate upload extension, payload size, and magic header bytes."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise SecurityValidationError(
            f"Unsupported file type {ext!r}; allowed: {sorted(ALLOWED_UPLOAD_EXTENSIONS)}"
        )
    if len(data) == 0:
        raise SecurityValidationError("Uploaded file is empty")
    if len(data) > max_bytes:
        raise SecurityValidationError(
            f"Uploaded file ({len(data)} bytes) exceeds max limit ({max_bytes} bytes)"
        )

    magic = _MAGIC_SIGNATURES.get(ext)
    if magic and not data.startswith(magic):
        raise SecurityValidationError(f"File header mismatch for extension {ext}")
    if ext == ".mp4" and len(data) >= 8 and b"ftyp" not in data[:32]:
        raise SecurityValidationError("Invalid MP4 container signature")
    if ext in {".json", ".geojson"}:
        stripped = data.lstrip()
        if not (stripped.startswith(b"{") or stripped.startswith(b"[")):
            raise SecurityValidationError("Invalid JSON/GeoJSON payload")
    return safe_name


def validate_coordinates(lat: float, lon: float) -> None:
    """Verify WGS84 coordinate bounds."""
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise SecurityValidationError(f"Coordinates out of WGS84 bounds: ({lat}, {lon})")
