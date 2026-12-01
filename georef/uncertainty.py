"""Uncertainty propagation for UAV georeferencing (GNSS + altitude + attitude errors).

Computes the 2x2 ground-plane ENU error covariance matrix using central finite
differences over independent sensor noise sources:
  Sigma_EN = J * diag(sigma_gnss_e^2, sigma_gnss_n^2, sigma_alt^2,
                      sigma_yaw^2, sigma_pitch^2, sigma_roll^2) * J^T
and derives the 95% confidence radius (Rayleigh / chi-squared 2-DOF) for map display
and uncertainty-aware priority/routing decisions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from georef.camera_model import CameraIntrinsics, GeorefValidationError, UAVPose
from georef.raycaster import GeorefResult, raycast_pixel_to_ground

# sqrt(chi2.ppf(0.95, df=2)) = sqrt(5.991464547107979)
_CHI2_95_2DOF_SCALE = 2.447746830680816


@dataclass(frozen=True)
class SensorNoiseModel:
    """1-sigma measurement uncertainties for UAV navigation and gimbal sensors."""

    gnss_horizontal_sigma_m: float = 1.8
    altitude_sigma_m: float = 1.2
    yaw_sigma_deg: float = 0.8
    pitch_sigma_deg: float = 0.6
    roll_sigma_deg: float = 0.6

    def __post_init__(self) -> None:
        for field_name in (
            "gnss_horizontal_sigma_m",
            "altitude_sigma_m",
            "yaw_sigma_deg",
            "pitch_sigma_deg",
            "roll_sigma_deg",
        ):
            val = getattr(self, field_name)
            if val < 0.0 or not math.isfinite(val):
                raise GeorefValidationError(f"{field_name} must be finite and >= 0, got {val}")


@dataclass(frozen=True)
class UncertaintyEstimate:
    """Propagated ground-plane positional uncertainty metrics."""

    sigma_east_m: float
    sigma_north_m: float
    cov_en_m2: float
    semi_major_m: float
    semi_minor_m: float
    rms_sigma_m: float
    confidence_radius_95_m: float
    uncertainty_tier: str


@dataclass(frozen=True)
class UncertainGeorefPoint:
    """Complete georeferenced ground point paired with its 95% confidence circle."""

    georef: GeorefResult
    uncertainty: UncertaintyEstimate


def _classify_uncertainty_tier(radius_95_m: float) -> str:
    if radius_95_m <= 6.0:
        return "LOW"
    if radius_95_m <= 12.0:
        return "MODERATE"
    return "HIGH"


def _raycast_enu_offset(u: float, v: float, pose: UAVPose, intrinsics: CameraIntrinsics) -> tuple[float, float]:
    res = raycast_pixel_to_ground(u, v, pose, intrinsics)
    return res.east_offset_m, res.north_offset_m


def propagate_georef_uncertainty(
    u: float,
    v: float,
    pose: UAVPose,
    intrinsics: CameraIntrinsics,
    noise_model: SensorNoiseModel | None = None,
) -> UncertaintyEstimate:
    """Propagate GNSS, altitude, and IMU attitude errors into ground-plane uncertainty."""
    model = noise_model or SensorNoiseModel()

    # Step sizes for central differences (meters / degrees)
    d_alt = max(0.05, min(0.5, pose.altitude_agl_m * 0.05))
    d_ang = 0.05

    # Altitude sensitivity (respecting min altitude bound)
    alt_plus = UAVPose(
        pose.latitude, pose.longitude, min(15000.0, pose.altitude_agl_m + d_alt),
        pose.yaw_deg, pose.pitch_deg, pose.roll_deg,
    )
    alt_minus = UAVPose(
        pose.latitude, pose.longitude, max(0.5, pose.altitude_agl_m - d_alt),
        pose.yaw_deg, pose.pitch_deg, pose.roll_deg,
    )
    e_ap, n_ap = _raycast_enu_offset(u, v, alt_plus, intrinsics)
    e_am, n_am = _raycast_enu_offset(u, v, alt_minus, intrinsics)
    alt_span = alt_plus.altitude_agl_m - alt_minus.altitude_agl_m
    de_dalt = (e_ap - e_am) / alt_span
    dn_dalt = (n_ap - n_am) / alt_span

    # Yaw sensitivity
    yaw_plus = UAVPose(
        pose.latitude, pose.longitude, pose.altitude_agl_m,
        pose.yaw_deg + d_ang, pose.pitch_deg, pose.roll_deg,
    )
    yaw_minus = UAVPose(
        pose.latitude, pose.longitude, pose.altitude_agl_m,
        pose.yaw_deg - d_ang, pose.pitch_deg, pose.roll_deg,
    )
    e_yp, n_yp = _raycast_enu_offset(u, v, yaw_plus, intrinsics)
    e_ym, n_ym = _raycast_enu_offset(u, v, yaw_minus, intrinsics)
    de_dyaw = (e_yp - e_ym) / (2.0 * d_ang)
    dn_dyaw = (n_yp - n_ym) / (2.0 * d_ang)

    # Pitch sensitivity (clamped inside [-90, 15])
    p_hi = min(15.0, pose.pitch_deg + d_ang)
    p_lo = max(-90.0, pose.pitch_deg - d_ang)
    pitch_plus = UAVPose(
        pose.latitude, pose.longitude, pose.altitude_agl_m,
        pose.yaw_deg, p_hi, pose.roll_deg,
    )
    pitch_minus = UAVPose(
        pose.latitude, pose.longitude, pose.altitude_agl_m,
        pose.yaw_deg, p_lo, pose.roll_deg,
    )
    e_pp, n_pp = _raycast_enu_offset(u, v, pitch_plus, intrinsics)
    e_pm, n_pm = _raycast_enu_offset(u, v, pitch_minus, intrinsics)
    p_span = p_hi - p_lo
    de_dpitch = (e_pp - e_pm) / p_span
    dn_dpitch = (n_pp - n_pm) / p_span

    # Roll sensitivity (clamped inside [-90, 90])
    r_hi = min(90.0, pose.roll_deg + d_ang)
    r_lo = max(-90.0, pose.roll_deg - d_ang)
    roll_plus = UAVPose(
        pose.latitude, pose.longitude, pose.altitude_agl_m,
        pose.yaw_deg, pose.pitch_deg, r_hi,
    )
    roll_minus = UAVPose(
        pose.latitude, pose.longitude, pose.altitude_agl_m,
        pose.yaw_deg, pose.pitch_deg, r_lo,
    )
    e_rp, n_rp = _raycast_enu_offset(u, v, roll_plus, intrinsics)
    e_rm, n_rm = _raycast_enu_offset(u, v, roll_minus, intrinsics)
    r_span = r_hi - r_lo
    de_droll = (e_rp - e_rm) / r_span
    dn_droll = (n_rp - n_rm) / r_span

    # Combine variances from GNSS (1-to-1 horizontal ENU translation) + raycast sensitivities
    var_gnss = model.gnss_horizontal_sigma_m ** 2
    var_alt = model.altitude_sigma_m ** 2
    var_yaw = model.yaw_sigma_deg ** 2
    var_pitch = model.pitch_sigma_deg ** 2
    var_roll = model.roll_sigma_deg ** 2

    var_e = (
        var_gnss
        + (de_dalt ** 2) * var_alt
        + (de_dyaw ** 2) * var_yaw
        + (de_dpitch ** 2) * var_pitch
        + (de_droll ** 2) * var_roll
    )
    var_n = (
        var_gnss
        + (dn_dalt ** 2) * var_alt
        + (dn_dyaw ** 2) * var_yaw
        + (dn_dpitch ** 2) * var_pitch
        + (dn_droll ** 2) * var_roll
    )
    cov_en = (
        de_dalt * dn_dalt * var_alt
        + de_dyaw * dn_dyaw * var_yaw
        + de_dpitch * dn_dpitch * var_pitch
        + de_droll * dn_droll * var_roll
    )

    # 2x2 symmetric matrix eigenvalues: lambda = (tr +- sqrt((var_e - var_n)^2 + 4*cov_en^2)) / 2
    trace = var_e + var_n
    disc = math.sqrt(max(0.0, (var_e - var_n) ** 2 + 4.0 * cov_en * cov_en))
    lambda_max = max(0.0, 0.5 * (trace + disc))
    lambda_min = max(0.0, 0.5 * (trace - disc))

    semi_major = math.sqrt(lambda_max)
    semi_minor = math.sqrt(lambda_min)
    rms_sigma = math.sqrt(max(0.0, trace))
    radius_95 = _CHI2_95_2DOF_SCALE * semi_major

    return UncertaintyEstimate(
        sigma_east_m=math.sqrt(max(0.0, var_e)),
        sigma_north_m=math.sqrt(max(0.0, var_n)),
        cov_en_m2=cov_en,
        semi_major_m=semi_major,
        semi_minor_m=semi_minor,
        rms_sigma_m=rms_sigma,
        confidence_radius_95_m=radius_95,
        uncertainty_tier=_classify_uncertainty_tier(radius_95),
    )


def georeference_with_uncertainty(
    u: float,
    v: float,
    pose: UAVPose,
    intrinsics: CameraIntrinsics,
    noise_model: SensorNoiseModel | None = None,
    max_range_m: float = 5000.0,
) -> UncertainGeorefPoint:
    """Project pixel (u, v) to WGS84 and attach its propagated 95% confidence radius."""
    georef = raycast_pixel_to_ground(u, v, pose, intrinsics, max_range_m=max_range_m)
    uncertainty = propagate_georef_uncertainty(u, v, pose, intrinsics, noise_model=noise_model)
    return UncertainGeorefPoint(georef=georef, uncertainty=uncertainty)
