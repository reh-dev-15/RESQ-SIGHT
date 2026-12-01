"""Security, rate-limiting, upload validation, and API handler integration tests."""

from __future__ import annotations

import unittest

from api.routes_detection import handle_media_upload
from api.routes_georef import get_georef_accuracy_report, project_pixel_endpoint
from api.routes_planning import run_mission_planning, submit_commander_decision
from api.security import (
    RateLimitExceededError,
    SecurityValidationError,
    TokenBucketRateLimiter,
    resolve_safe_path,
    validate_upload_bytes,
)
from pathlib import Path


class TestSecurityAndApiHandlers(unittest.TestCase):
    """Verify input validation, magic-byte upload checks, path traversal blocks, and rate limits."""

    def test_upload_validation_blocks_bad_extensions_and_magic_bytes(self) -> None:
        with self.assertRaises(SecurityValidationError):
            validate_upload_bytes("malware.exe", b"MZ...", 1024 * 1024)
        with self.assertRaises(SecurityValidationError):
            validate_upload_bytes("fake.png", b"NOT_A_PNG", 1024 * 1024)
        with self.assertRaises(SecurityValidationError):
            validate_upload_bytes("empty.json", b"", 1024 * 1024)
        with self.assertRaises(SecurityValidationError):
            validate_upload_bytes("fake.mp4", b"NOT_MP4_DATA_STREAM", 1024 * 1024)
        with self.assertRaises(SecurityValidationError):
            validate_upload_bytes("huge.json", b"{}" * 200, max_bytes=100)

        ok_name = validate_upload_bytes("frame.png", b"\x89PNG\r\n\x1a\n\x00\x00", 1024 * 1024)
        self.assertEqual(ok_name, "frame.png")

    def test_path_traversal_blocked(self) -> None:
        base = Path("/tmp/resq_test_dir")
        # sanitize_filename strips directories; explicit null bytes or dot names fail
        with self.assertRaises(SecurityValidationError):
            resolve_safe_path(base, "..")
        safe = resolve_safe_path(base, "../../etc/passwd")
        self.assertEqual(safe.parent, base.resolve())

    def test_rate_limiter_enforces_quota(self) -> None:
        limiter = TokenBucketRateLimiter(requests_per_minute=2)
        limiter.check_allowed("10.0.0.1")
        limiter.check_allowed("10.0.0.1")
        with self.assertRaises(RateLimitExceededError):
            limiter.check_allowed("10.0.0.1")

    def test_api_handlers_end_to_end(self) -> None:
        acc = get_georef_accuracy_report()
        self.assertTrue(acc["summary"]["meets_target"])
        self.assertIn("noise_stress", acc)
        self.assertTrue(acc["noise_stress"]["meets_target_10m"])

        proj = project_pixel_endpoint(
            {"latitude": 19.8135, "longitude": 85.8312, "altitude_agl_m": 100.0, "pixel_u": 960, "pixel_v": 540}
        )
        self.assertAlmostEqual(proj["east_offset_m"], 0.0, places=3)

        plan = run_mission_planning(edge_mode=False, available_teams=4)
        self.assertLessEqual(len(plan["assignments"]), 4)
        first_id = plan["assignments"][0]["assignment_id"]
        updated = submit_commander_decision({"assignment_id": first_id, "action": "APPROVE", "note": "OK"})
        self.assertEqual(updated["assignments"][0]["status"], "APPROVED")

        up_res = handle_media_upload("test_scene.json", b'{"ok": true}', client_ip="127.0.0.99")
        self.assertEqual(up_res["status"], "accepted")


if __name__ == "__main__":
    unittest.main()
