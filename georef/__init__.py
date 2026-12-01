"""Uncertainty-aware UAV camera-to-ground georeferencing package for ResQ-Sight."""

from georef.camera_model import (
    CameraIntrinsics,
    GeorefValidationError,
    UAVPose,
    camera_to_enu_rotation,
    pixel_to_camera_ray,
)
from georef.evaluator import (
    AccuracyReport,
    GCPEvaluationRecord,
    GeorefEvaluator,
    GroundControlObservation,
)
from georef.raycaster import (
    GeorefResult,
    RayHorizonError,
    enu_offset_to_wgs84,
    haversine_distance_m,
    raycast_bbox_center,
    raycast_pixel_to_ground,
    wgs84_to_enu_offset,
)
from georef.uncertainty import (
    SensorNoiseModel,
    UncertainGeorefPoint,
    UncertaintyEstimate,
    georeference_with_uncertainty,
    propagate_georef_uncertainty,
)

__all__ = [
    "AccuracyReport",
    "CameraIntrinsics",
    "GCPEvaluationRecord",
    "GeorefEvaluator",
    "GeorefResult",
    "GeorefValidationError",
    "GroundControlObservation",
    "RayHorizonError",
    "SensorNoiseModel",
    "UAVPose",
    "UncertainGeorefPoint",
    "UncertaintyEstimate",
    "camera_to_enu_rotation",
    "enu_offset_to_wgs84",
    "georeference_with_uncertainty",
    "haversine_distance_m",
    "pixel_to_camera_ray",
    "propagate_georef_uncertainty",
    "raycast_bbox_center",
    "raycast_pixel_to_ground",
    "wgs84_to_enu_offset",
]
