"""3D ray-to-ground-plane intersection and WGS84 geodetic projection.

Uses `pyproj` (EPSG:4326 <-> EPSG:4978) when installed, with an exact
WGS84 ellipsoid ECEF/Bowring analytical fallback so georeferencing remains
accurate to sub-millimeter precision in offline or constrained environments.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from georef.camera_model import (
    CameraIntrinsics,
    GeorefValidationError,
    UAVPose,
    camera_to_enu_rotation,
    mat_vec_mul,
    pixel_to_camera_ray,
)

# WGS84 ellipsoid constants
_WGS84_A = 6378137.0
_WGS84_F = 1.0 / 298.257223563
_WGS84_B = _WGS84_A * (1.0 - _WGS84_F)
_WGS84_E2 = 2.0 * _WGS84_F - _WGS84_F * _WGS84_F
_WGS84_EP2 = (_WGS84_A * _WGS84_A - _WGS84_B * _WGS84_B) / (_WGS84_B * _WGS84_B)

try:
    from pyproj import Transformer  # type: ignore[import-not-found]

    _HAS_PYPROJ = True
    _LLA_TO_ECEF = Transformer.from_crs("EPSG:4326", "EPSG:4978", always_xy=True)
    _ECEF_TO_LLA = Transformer.from_crs("EPSG:4978", "EPSG:4326", always_xy=True)
except ImportError:
    _HAS_PYPROJ = False
    _LLA_TO_ECEF = None
    _ECEF_TO_LLA = None


class RayHorizonError(ValueError):
    """Raised when a camera pixel ray points above the horizon or exceeds max range."""


@dataclass(frozen=True)
class GeorefResult:
    """Result of projecting a single image pixel onto the ground plane."""

    latitude: float
    longitude: float
    east_offset_m: float
    north_offset_m: float
    slant_range_m: float
    ground_sample_distance_m: float


def _lla_to_ecef(lat_deg: float, lon_deg: float, alt_m: float = 0.0) -> tuple[float, float, float]:
    if _HAS_PYPROJ and _LLA_TO_ECEF is not None:
        x, y, z = _LLA_TO_ECEF.transform(lon_deg, lat_deg, alt_m)
        return float(x), float(y), float(z)

    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    n = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
    x = (n + alt_m) * cos_lat * math.cos(lon)
    y = (n + alt_m) * cos_lat * math.sin(lon)
    z = (n * (1.0 - _WGS84_E2) + alt_m) * sin_lat
    return x, y, z


def _ecef_to_lla(x: float, y: float, z: float) -> tuple[float, float, float]:
    if _HAS_PYPROJ and _ECEF_TO_LLA is not None:
        lon, lat, alt = _ECEF_TO_LLA.transform(x, y, z)
        return float(lat), float(lon), float(alt)

    # Bowring's exact closed-form/iterative geodetic conversion
    p = math.hypot(x, y)
    if p < 1e-12:
        lat = 90.0 if z >= 0 else -90.0
        return lat, 0.0, abs(z) - _WGS84_B

    theta = math.atan2(z * _WGS84_A, p * _WGS84_B)
    sin_t = math.sin(theta)
    cos_t = math.cos(theta)
    lat = math.atan2(
        z + _WGS84_EP2 * _WGS84_B * sin_t * sin_t * sin_t,
        p - _WGS84_E2 * _WGS84_A * cos_t * cos_t * cos_t,
    )
    lon = math.atan2(y, x)
    sin_lat = math.sin(lat)
    n = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
    alt = p / max(math.cos(lat), 1e-12) - n
    return math.degrees(lat), math.degrees(lon), alt


def enu_offset_to_wgs84(
    origin_lat: float,
    origin_lon: float,
    east_m: float,
    north_m: float,
    up_m: float = 0.0,
) -> tuple[float, float]:
    """Convert local ENU meter offsets from an origin (lat, lon) to WGS84 (lat, lon)."""
    if not (-90.0 <= origin_lat <= 90.0) or not (-180.0 <= origin_lon <= 180.0):
        raise GeorefValidationError("Origin coordinates out of valid WGS84 bounds")

    x0, y0, z0 = _lla_to_ecef(origin_lat, origin_lon, 0.0)
    lat_r = math.radians(origin_lat)
    lon_r = math.radians(origin_lon)
    sin_lat, cos_lat = math.sin(lat_r), math.cos(lat_r)
    sin_lon, cos_lon = math.sin(lon_r), math.cos(lon_r)

    dx = -sin_lon * east_m - sin_lat * cos_lon * north_m + cos_lat * cos_lon * up_m
    dy = cos_lon * east_m - sin_lat * sin_lon * north_m + cos_lat * sin_lon * up_m
    dz = cos_lat * north_m + sin_lat * up_m

    lat, lon, _ = _ecef_to_lla(x0 + dx, y0 + dy, z0 + dz)
    return lat, lon


def wgs84_to_enu_offset(
    origin_lat: float,
    origin_lon: float,
    target_lat: float,
    target_lon: float,
) -> tuple[float, float]:
    """Compute local East/North meter offsets from origin to target WGS84 point."""
    x0, y0, z0 = _lla_to_ecef(origin_lat, origin_lon, 0.0)
    x1, y1, z1 = _lla_to_ecef(target_lat, target_lon, 0.0)
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0

    lat_r = math.radians(origin_lat)
    lon_r = math.radians(origin_lon)
    sin_lat, cos_lat = math.sin(lat_r), math.cos(lat_r)
    sin_lon, cos_lon = math.sin(lon_r), math.cos(lon_r)

    east = -sin_lon * dx + cos_lon * dy
    north = -sin_lat * cos_lon * dx - sin_lat * sin_lon * dy + cos_lat * dz
    return east, north


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 coordinates."""
    r_earth = 6371008.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r_earth * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


@lru_cache(maxsize=4096)
def _raycast_enu_cached(
    u_q: float,
    v_q: float,
    alt_q: float,
    yaw_q: float,
    pitch_q: float,
    roll_q: float,
    img_w: int,
    img_h: int,
    f_mm: float,
    sw_mm: float,
    sh_mm: float,
    cx: float,
    cy: float,
) -> tuple[float, float, float, float]:
    intrinsics = CameraIntrinsics(
        image_width_px=img_w,
        image_height_px=img_h,
        focal_length_mm=f_mm,
        sensor_width_mm=sw_mm,
        sensor_height_mm=sh_mm,
        principal_x_px=cx,
        principal_y_px=cy,
    )
    ray_cam = pixel_to_camera_ray(u_q, v_q, intrinsics)
    rot_enu_cam = camera_to_enu_rotation(yaw_q, pitch_q, roll_q)
    ray_enu = mat_vec_mul(rot_enu_cam, ray_cam)

    # Downward ray must have negative Up component
    if ray_enu[2] >= -0.05:
        raise RayHorizonError(
            f"Ray points at or above horizon (r_U={ray_enu[2]:.4f}); cannot intersect flat ground plane"
        )

    slant_range = -alt_q / ray_enu[2]
    east_m = slant_range * ray_enu[0]
    north_m = slant_range * ray_enu[1]
    gsd_m = slant_range / ((intrinsics.fx_px + intrinsics.fy_px) * 0.5)
    return east_m, north_m, slant_range, gsd_m


def raycast_pixel_to_ground(
    u: float,
    v: float,
    pose: UAVPose,
    intrinsics: CameraIntrinsics,
    max_range_m: float = 5000.0,
) -> GeorefResult:
    """Cast a 3D ray from the UAV camera through pixel (u, v) to the flat ground plane."""
    cx = intrinsics.principal_x_px if intrinsics.principal_x_px is not None else intrinsics.image_width_px / 2.0
    cy = intrinsics.principal_y_px if intrinsics.principal_y_px is not None else intrinsics.image_height_px / 2.0

    east_m, north_m, slant_range, gsd_m = _raycast_enu_cached(
        round(float(u), 4),
        round(float(v), 4),
        round(pose.altitude_agl_m, 4),
        round(pose.yaw_deg, 5),
        round(pose.pitch_deg, 5),
        round(pose.roll_deg, 5),
        intrinsics.image_width_px,
        intrinsics.image_height_px,
        intrinsics.focal_length_mm,
        intrinsics.sensor_width_mm,
        intrinsics.sensor_height_mm,
        cx,
        cy,
    )

    horizontal_dist = math.hypot(east_m, north_m)
    if horizontal_dist > max_range_m:
        raise RayHorizonError(
            f"Ground intersection range {horizontal_dist:.1f} m exceeds safety bound {max_range_m:.1f} m"
        )

    lat, lon = enu_offset_to_wgs84(pose.latitude, pose.longitude, east_m, north_m, 0.0)
    return GeorefResult(
        latitude=lat,
        longitude=lon,
        east_offset_m=east_m,
        north_offset_m=north_m,
        slant_range_m=slant_range,
        ground_sample_distance_m=gsd_m,
    )


def raycast_bbox_center(
    bbox_xyxy: tuple[float, float, float, float],
    pose: UAVPose,
    intrinsics: CameraIntrinsics,
    use_bottom_center: bool = True,
    max_range_m: float = 5000.0,
) -> GeorefResult:
    """Georeference a detection bounding box (x1, y1, x2, y2).

    Defaults to bottom-center (ground contact footprint for buildings/vehicles/people)
    when `use_bottom_center=True`, reducing parallax offset for tall structures.
    """
    x1, y1, x2, y2 = bbox_xyxy
    if x2 < x1 or y2 < y1:
        raise GeorefValidationError(f"Invalid bounding box coordinates: {bbox_xyxy}")
    u = 0.5 * (x1 + x2)
    v = y2 if use_bottom_center else 0.5 * (y1 + y2)
    return raycast_pixel_to_ground(u, v, pose, intrinsics, max_range_m=max_range_m)
