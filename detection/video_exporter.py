"""MP4 annotated UAV video exporter using pure-Python frame synthesis and ffmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from detection.detector import DetectionRecord, FrameTelemetry
from georef.camera_model import GeorefValidationError

_VIDEO_W = 960
_VIDEO_H = 540

# Compact 5x7 uppercase/numeric bitmap glyphs for dependency-free HUD rendering
_FONT_5X7: dict[str, tuple[str, ...]] = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10011", "10101", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "11110", "10001", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}


def _fill_rect(buf: bytearray, x0: int, y0: int, w: int, h: int, rgb: tuple[int, int, int]) -> None:
    r, g, b = rgb
    x_start = max(0, x0)
    y_start = max(0, y0)
    x_end = min(_VIDEO_W, x0 + w)
    y_end = min(_VIDEO_H, y0 + h)
    if x_start >= x_end or y_start >= y_end:
        return
    row_bytes = bytes((r, g, b)) * (x_end - x_start)
    for y in range(y_start, y_end):
        off = (y * _VIDEO_W + x_start) * 3
        buf[off : off + len(row_bytes)] = row_bytes


def _stroke_rect(buf: bytearray, x0: int, y0: int, w: int, h: int, rgb: tuple[int, int, int], t: int = 3) -> None:
    _fill_rect(buf, x0, y0, w, t, rgb)
    _fill_rect(buf, x0, y0 + h - t, w, t, rgb)
    _fill_rect(buf, x0, y0, t, h, rgb)
    _fill_rect(buf, x0 + w - t, y0, t, h, rgb)


def _draw_text(buf: bytearray, x0: int, y0: int, text: str, rgb: tuple[int, int, int], scale: int = 2) -> None:
    cursor = x0
    for ch in text.upper():
        glyph = _FONT_5X7.get(ch, _FONT_5X7[" "])
        for row_idx, row_bits in enumerate(glyph):
            for col_idx, bit in enumerate(row_bits):
                if bit == "1":
                    _fill_rect(buf, cursor + col_idx * scale, y0 + row_idx * scale, scale, scale, rgb)
        cursor += 6 * scale


def _build_base_terrain() -> bytearray:
    """Create a reusable 960x540 simulated aerial urban-flood corridor backdrop."""
    buf = bytearray(_VIDEO_W * _VIDEO_H * 3)
    # Dark urban earth & vegetation base
    _fill_rect(buf, 0, 0, _VIDEO_W, _VIDEO_H, (26, 38, 52))
    # Adyar-style floodwater channel across middle
    _fill_rect(buf, 0, 225, _VIDEO_W, 135, (28, 72, 112))
    _fill_rect(buf, 180, 200, 560, 175, (32, 82, 126))
    # Main asphalt arterial roads + bridge
    _fill_rect(buf, 270, 0, 26, _VIDEO_H, (68, 78, 92))
    _fill_rect(buf, 0, 290, _VIDEO_W, 20, (74, 84, 98))
    # Urban building rooftops
    for rx, ry, rw, rh in ((60, 80, 95, 70), (540, 110, 130, 85), (720, 95, 110, 65), (460, 380, 140, 80), (100, 390, 120, 75)):
        _fill_rect(buf, rx, ry, rw, rh, (52, 65, 82))
        _stroke_rect(buf, rx, ry, rw, rh, (90, 106, 126), t=2)
    return buf


def export_annotated_mp4(
    frames: list[FrameTelemetry],
    detections: list[DetectionRecord],
    output_dir: Path,
    filename: str = "annotated_uav_demo.mp4",
    priority_label: str = "CRITICAL",
    priority_score: float = 94.8,
) -> Path | None:
    """Render annotated UAV frames with boxes, priority badge, and HUD to an .mp4 file."""
    safe_name = Path(filename).name
    if not safe_name.endswith(".mp4") or safe_name in {"", ".", ".."}:
        raise GeorefValidationError(f"Unsafe MP4 filename: {filename!r}")

    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = (output_dir / safe_name).resolve()
    if out_path.parent != output_dir.resolve():
        raise GeorefValidationError("Path traversal detected in MP4 export target")

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None or not frames:
        return None

    base = _build_base_terrain()
    class_palette: dict[str, tuple[tuple[int, int, int], str]] = {
        "person": ((220, 38, 38), "PERSON"),
        "damaged_building": ((217, 119, 6), "DMG BLDG"),
        "flooded_area": ((2, 132, 199), "FLOOD"),
        "vehicle": ((124, 58, 237), "VEHICLE"),
        "building": ((15, 118, 110), "BLDG"),
    }

    raw_stream = bytearray()
    sx = _VIDEO_W / 1920.0
    sy = _VIDEO_H / 1080.0

    for frame in frames:
        frame_dets = [d for d in detections if d.frame_id == frame.frame_id]
        for sub_idx in range(6):
            canvas = bytearray(base)
            # Subtle UAV sensor sweep bar to show real video progression
            sweep_y = int(((sub_idx * 90) + 40) % _VIDEO_H)
            _fill_rect(canvas, 0, sweep_y, _VIDEO_W, 2, (56, 189, 248))

            for det in frame_dets:
                x1, y1, x2, y2 = det.bbox_xyxy
                bx = int(x1 * sx)
                by = int(y1 * sy)
                bw = max(12, int((x2 - x1) * sx))
                bh = max(12, int((y2 - y1) * sy))
                rgb, tag = class_palette.get(det.class_name, ((100, 116, 139), det.class_name.upper()))
                _stroke_rect(canvas, bx, by, bw, bh, rgb, t=3)
                label = f"{tag} {det.confidence:.2f}"
                _fill_rect(canvas, bx, max(4, by - 20), len(label) * 12 + 12, 20, rgb)
                _draw_text(canvas, bx + 5, max(7, by - 17), label, (255, 255, 255), scale=2)

            # Top priority badge
            _fill_rect(canvas, 18, 16, 480, 34, (15, 23, 42))
            _stroke_rect(canvas, 18, 16, 480, 34, (245, 158, 11), t=2)
            _draw_text(
                canvas,
                28,
                26,
                f"PRIORITY {priority_label} ({priority_score:.1f}/100) {frame.frame_id}",
                (248, 250, 252),
                scale=2,
            )

            # Bottom GNSS telemetry HUD
            _fill_rect(canvas, 18, _VIDEO_H - 36, 760, 26, (15, 23, 42))
            _draw_text(
                canvas,
                26,
                _VIDEO_H - 30,
                f"TN GNSS {frame.pose.latitude:.4f}N {frame.pose.longitude:.4f}E AGL {frame.pose.altitude_agl_m:.0f}M PITCH {frame.pose.pitch_deg:.0f}",
                (203, 213, 225),
                scale=2,
            )
            raw_stream.extend(canvas)

    cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{_VIDEO_W}x{_VIDEO_H}",
        "-r",
        "4",
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    subprocess.run(cmd, input=bytes(raw_stream), check=True, timeout=20)
    return out_path
