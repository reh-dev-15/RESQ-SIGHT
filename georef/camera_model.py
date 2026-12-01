"""Pinhole camera intrinsics, UAV pose validation, and 3D attitude kinematics.

Coordinate Frame Conventions:
- Image Frame (u, v): u right [0, W], v down [0, H] in pixels.
- Camera Frame (Xc, Yc, Zc): +Xc right, +Yc down, +Zc optical axis forward.
- Local ENU Frame (E, N, U): +E East, +N North, +U Up (meters).
- Attitude Angles (degrees):
  - yaw_deg: clockwise from True North (0=N, 90=E, 180=S, 270=W).
  - pitch_deg: elevation relative to horizontal (-90=nadir straight down, 0=horizon).
  - roll_deg: clockwise rotation around optical axis (+Zc).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

Matrix3x3 = tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
Vec3 = tuple[float, float, float]


class GeorefValidationError(ValueError):
    """Raised when camera intrinsics, pixel coords, or GNSS/IMU pose fail validation."""


def _validate_finite(name: str, value: float) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise GeorefValidationError(f"{name} must be a finite number, got {value!r}")
    return float(value)


@dataclass(frozen=True)
class CameraIntrinsics:
    """Validated pinhole camera intrinsic parameters."""

    image_width_px: int
    image_height_px: int
    focal_length_mm: float
    sensor_width_mm: float
    sensor_height_mm: float
    principal_x_px: float | None = None
    principal_y_px: float | None = None

    def __post_init__(self) -> None:
        if not (1 <= self.image_width_px <= 16384):
            raise GeorefValidationError(f"image_width_px out of range: {self.image_width_px}")
        if not (1 <= self.image_height_px <= 16384):
            raise GeorefValidationError(f"image_height_px out of range: {self.image_height_px}")

        f_mm = _validate_finite("focal_length_mm", self.focal_length_mm)
        sw_mm = _validate_finite("sensor_width_mm", self.sensor_width_mm)
        sh_mm = _validate_finite("sensor_height_mm", self.sensor_height_mm)
        if not (0.5 <= f_mm <= 2000.0):
            raise GeorefValidationError(f"focal_length_mm out of range (0.5..2000): {f_mm}")
        if not (0.5 <= sw_mm <= 200.0) or not (0.5 <= sh_mm <= 200.0):
            raise GeorefValidationError("sensor dimensions must be within 0.5..200.0 mm")

        cx = self.image_width_px / 2.0 if self.principal_x_px is None else _validate_finite("principal_x_px", self.principal_x_px)
        cy = self.image_height_px / 2.0 if self.principal_y_px is None else _validate_finite("principal_y_px", self.principal_y_px)
        if not (0.0 <= cx <= self.image_width_px) or not (0.0 <= cy <= self.image_height_px):
            raise GeorefValidationError("Principal point must lie inside image bounds")

        object.__setattr__(self, "principal_x_px", cx)
        object.__setattr__(self, "principal_y_px", cy)

    @property
    def fx_px(self) -> float:
        """Horizontal focal length in pixels."""
        return (self.focal_length_mm / self.sensor_width_mm) * float(self.image_width_px)

    @property
    def fy_px(self) -> float:
        """Vertical focal length in pixels."""
        return (self.focal_length_mm / self.sensor_height_mm) * float(self.image_height_px)


@dataclass(frozen=True)
class UAVPose:
    """Validated UAV GNSS position and gimbal/airframe attitude."""

    latitude: float
    longitude: float
    altitude_agl_m: float
    yaw_deg: float = 0.0
    pitch_deg: float = -90.0
    roll_deg: float = 0.0

    def __post_init__(self) -> None:
        lat = _validate_finite("latitude", self.latitude)
        lon = _validate_finite("longitude", self.longitude)
        alt = _validate_finite("altitude_agl_m", self.altitude_agl_m)
        yaw = _validate_finite("yaw_deg", self.yaw_deg)
        pitch = _validate_finite("pitch_deg", self.pitch_deg)
        roll = _validate_finite("roll_deg", self.roll_deg)

        if not (-90.0 <= lat <= 90.0):
            raise GeorefValidationError(f"latitude must be in [-90, 90], got {lat}")
        if not (-180.0 <= lon <= 180.0):
            raise GeorefValidationError(f"longitude must be in [-180, 180], got {lon}")
        if not (0.5 <= alt <= 15000.0):
            raise GeorefValidationError(f"altitude_agl_m must be in [0.5, 15000], got {alt}")
        if not (-360.0 <= yaw <= 360.0):
            raise GeorefValidationError(f"yaw_deg must be in [-360, 360], got {yaw}")
        if not (-90.0 <= pitch <= 15.0):
            raise GeorefValidationError(f"pitch_deg must be in [-90, 15], got {pitch}")
        if not (-90.0 <= roll <= 90.0):
            raise GeorefValidationError(f"roll_deg must be in [-90, 90], got {roll}")


def _mat_mul(a: Matrix3x3, b: Matrix3x3) -> Matrix3x3:
    return tuple(
        tuple(
            a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j]
            for j in range(3)
        )
        for i in range(3)
    )  # type: ignore[return-value]


def mat_vec_mul(m: Matrix3x3, v: Vec3) -> Vec3:
    """Multiply a 3x3 rotation matrix by a 3D column vector."""
    return (
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    )


@lru_cache(maxsize=2048)
def camera_to_enu_rotation(yaw_deg: float, pitch_deg: float, roll_deg: float) -> Matrix3x3:
    """Compute orthonormal rotation matrix R_{ENU <- Camera}.

    Builds R = R_yaw(psi) @ R_base @ R_pitch(theta) @ R_roll(phi) where:
    - At yaw=0, pitch=-90, roll=0 (nadir facing North):
      +Xc (image right) -> +East, +Yc (image down) -> -North (South), +Zc -> -Up (Down).
    """
    psi = math.radians(round(yaw_deg, 8))
    theta = math.radians(round(pitch_deg, 8))
    phi = math.radians(round(roll_deg, 8))

    r_roll: Matrix3x3 = (
        (math.cos(phi), -math.sin(phi), 0.0),
        (math.sin(phi), math.cos(phi), 0.0),
        (0.0, 0.0, 1.0),
    )
    r_pitch: Matrix3x3 = (
        (1.0, 0.0, 0.0),
        (0.0, math.cos(theta), -math.sin(theta)),
        (0.0, math.sin(theta), math.cos(theta)),
    )
    # Maps horizontal North-facing camera (+Xc=E, +Yc=-U, +Zc=N) into ENU
    r_base: Matrix3x3 = (
        (1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0),
        (0.0, -1.0, 0.0),
    )
    # Clockwise yaw around +Up axis
    r_yaw: Matrix3x3 = (
        (math.cos(psi), math.sin(psi), 0.0),
        (-math.sin(psi), math.cos(psi), 0.0),
        (0.0, 0.0, 1.0),
    )

    return _mat_mul(r_yaw, _mat_mul(r_base, _mat_mul(r_pitch, r_roll)))


def pixel_to_camera_ray(u: float, v: float, intrinsics: CameraIntrinsics) -> Vec3:
    """Convert pixel coordinates (u, v) to a unit ray vector in the camera frame."""
    u_val = _validate_finite("pixel_u", u)
    v_val = _validate_finite("pixel_v", v)
    if not (0.0 <= u_val <= float(intrinsics.image_width_px)):
        raise GeorefValidationError(f"pixel u={u_val} outside [0, {intrinsics.image_width_px}]")
    if not (0.0 <= v_val <= float(intrinsics.image_height_px)):
        raise GeorefValidationError(f"pixel v={v_val} outside [0, {intrinsics.image_height_px}]")

    cx = intrinsics.principal_x_px if intrinsics.principal_x_px is not None else intrinsics.image_width_px / 2.0
    cy = intrinsics.principal_y_px if intrinsics.principal_y_px is not None else intrinsics.image_height_px / 2.0

    dx = (u_val - cx) / intrinsics.fx_px
    dy = (v_val - cy) / intrinsics.fy_px
    dz = 1.0

    norm = math.sqrt(dx * dx + dy * dy + dz * dz)
    return (dx / norm, dy / norm, dz / norm)
