"""Pre- and post-disaster optical + SAR satellite change detection for flood & damage flagging.

Combines normalized RGB radiometric change, structural change, water-index delta,
and Sentinel-1 / EOS-04 style C-band SAR VV backscatter thresholding (specular water drop).
Hyperspectral SWIR/VNIR material & water-contamination classification is documented
as a planned next-phase sensor extension.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from detection.detector import DetectionRecord
from georef.camera_model import GeorefValidationError


@dataclass(frozen=True)
class SatelliteTileInput:
    """Pre/post optical and SAR satellite tile radiometric & backscatter summaries."""

    tile_id: str
    zone_id: str
    center_lat: float
    center_lon: float
    radius_m: float
    pre_mean_rgb: tuple[float, float, float]
    post_mean_rgb: tuple[float, float, float]
    structural_change_ratio: float
    water_index_delta: float
    pre_vv_db: float = -11.0
    post_vv_db: float = -12.0

    def __post_init__(self) -> None:
        if not (-90.0 <= self.center_lat <= 90.0) or not (-180.0 <= self.center_lon <= 180.0):
            raise GeorefValidationError(f"Invalid satellite tile center: {self.tile_id}")
        if not (0.0 <= self.structural_change_ratio <= 1.0):
            raise GeorefValidationError("structural_change_ratio must be in [0, 1]")


@dataclass(frozen=True)
class ChangeDetectionZone:
    """Flagged satellite optical + SAR change-detection damage zone."""

    tile_id: str
    zone_id: str
    center_lat: float
    center_lon: float
    radius_m: float
    radiometric_delta: float
    water_index_delta: float
    sar_delta_db: float
    sar_post_vv_db: float
    sar_flood_flagged: bool
    damage_class: str
    severity_score: float


class SatelliteChangeDetector:
    """Detects flooded and damaged zones via optical change + SAR VV backscatter threshold."""

    def __init__(
        self,
        change_threshold: float = 0.25,
        sar_post_threshold_db: float = -16.0,
        sar_drop_threshold_db: float = -3.5,
    ) -> None:
        self.change_threshold = change_threshold
        self.sar_post_threshold_db = sar_post_threshold_db
        self.sar_drop_threshold_db = sar_drop_threshold_db

    @staticmethod
    def compute_radiometric_delta(
        pre_rgb: tuple[float, float, float],
        post_rgb: tuple[float, float, float],
    ) -> float:
        """Compute normalized L2 RGB difference in [0, 1]."""
        dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(pre_rgb, post_rgb)))
        return min(1.0, dist / math.sqrt(3.0 * (255.0 ** 2)))

    def is_sar_flood(self, pre_vv_db: float, post_vv_db: float) -> tuple[bool, float]:
        """Apply cloud-penetrating SAR specular-reflection threshold in dB."""
        delta_db = post_vv_db - pre_vv_db
        flagged = post_vv_db <= self.sar_post_threshold_db and delta_db <= self.sar_drop_threshold_db
        return flagged, round(delta_db, 2)

    def detect_changes(
        self,
        tiles: list[SatelliteTileInput],
        timestamp_iso: str = "2026-11-30T14:00:00Z",
    ) -> tuple[list[ChangeDetectionZone], list[DetectionRecord]]:
        """Flag damaged/flooded satellite tiles and convert them to DetectionRecord objects."""
        flagged_zones: list[ChangeDetectionZone] = []
        records: list[DetectionRecord] = []

        for tile in tiles:
            rad_delta = self.compute_radiometric_delta(tile.pre_mean_rgb, tile.post_mean_rgb)
            sar_flood, sar_delta_db = self.is_sar_flood(tile.pre_vv_db, tile.post_vv_db)
            sar_bonus = 0.12 if sar_flood else 0.0
            combined_index = (
                0.40 * rad_delta
                + 0.35 * tile.structural_change_ratio
                + 0.25 * max(0.0, tile.water_index_delta)
                + sar_bonus
            )
            if combined_index < self.change_threshold and not sar_flood:
                continue

            damage_class = (
                "flooded_area" if (sar_flood or tile.water_index_delta >= 0.40) else "damaged_building"
            )
            severity = round(min(10.0, combined_index * 13.0), 2)
            flagged_zones.append(
                ChangeDetectionZone(
                    tile_id=tile.tile_id,
                    zone_id=tile.zone_id,
                    center_lat=tile.center_lat,
                    center_lon=tile.center_lon,
                    radius_m=tile.radius_m,
                    radiometric_delta=round(rad_delta, 4),
                    water_index_delta=round(tile.water_index_delta, 4),
                    sar_delta_db=sar_delta_db,
                    sar_post_vv_db=round(tile.post_vv_db, 2),
                    sar_flood_flagged=sar_flood,
                    damage_class=damage_class,
                    severity_score=severity,
                )
            )
            records.append(
                DetectionRecord(
                    detection_id=f"{tile.tile_id}-CHG",
                    frame_id=tile.tile_id,
                    timestamp_iso=timestamp_iso,
                    class_name=damage_class,
                    confidence=round(min(0.99, 0.58 + combined_index * 0.45), 4),
                    bbox_xyxy=(0.0, 0.0, 512.0, 512.0),
                    latitude=tile.center_lat,
                    longitude=tile.center_lon,
                    confidence_radius_95_m=round(max(10.0, tile.radius_m * 0.2), 2),
                    uncertainty_tier="MODERATE",
                    source_type="satellite_sar_optical" if sar_flood else "satellite_change",
                )
            )
        return flagged_zones, records
