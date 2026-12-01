"""ImageInterpreterAgent: summarises UAV and satellite detections with uncertainty stats."""

from __future__ import annotations

import statistics
from collections import Counter

from agents.base import BaseAgent
from agents.schemas import ImageInterpreterInput, ImageSummary


class ImageInterpreterAgent(BaseAgent[ImageInterpreterInput, ImageSummary]):
    """Summarises detected people, vehicles, buildings, and flood/damage indicators."""

    name = "ImageInterpreterAgent"

    def run_deterministic(self, payload: ImageInterpreterInput) -> tuple[ImageSummary, str]:
        detections = payload.detections
        counts = dict(Counter(d.class_name for d in detections))
        if detections:
            mean_conf = statistics.fmean(d.confidence for d in detections)
            mean_unc = statistics.fmean(d.confidence_radius_95_m for d in detections)
            max_unc = max(d.confidence_radius_95_m for d in detections)
        else:
            mean_conf = 0.0
            mean_unc = 0.0
            max_unc = 0.0

        summary_text = (
            f"Processed {payload.telemetry.frames_processed} UAV frames ({payload.telemetry.model_name}, "
            f"stride={payload.telemetry.frame_stride}) and {len(payload.change_zones)} satellite change zones: "
            f"{counts.get('person', 0)} people, {counts.get('damaged_building', 0)} damaged buildings, "
            f"{counts.get('flooded_area', 0)} flood zones, {counts.get('vehicle', 0)} vehicles. "
            f"Mean 95% georef uncertainty is ±{mean_unc:.1f} m (max ±{max_unc:.1f} m)."
        )

        llm_note = self._try_optional_gemini_summary(
            f'Return JSON {{"summary": "..."}} summarizing in <=200 chars: {summary_text}'
        )
        mode = "gemini_enriched" if llm_note else "deterministic"

        out = ImageSummary(
            total_detections=len(detections),
            class_counts=counts,
            mean_confidence=round(mean_conf, 3),
            mean_uncertainty_m=round(mean_unc, 2),
            max_uncertainty_m=round(max_unc, 2),
            satellite_change_count=len(payload.change_zones),
            narrative_summary=llm_note or summary_text,
            mode=mode,
        )
        reasoning = (
            f"Aggregated {len(detections)} georeferenced detections across UAV and satellite change layers; "
            f"retained mean confidence {mean_conf:.2f} and propagated 95% error bounds (±{mean_unc:.1f} m)."
        )
        return out, reasoning
