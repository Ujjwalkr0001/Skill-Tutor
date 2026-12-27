"""Universal visual grounding engine resolving real target coordinates from observations."""

from __future__ import annotations

from backend.app.modules.m07_9_perception.schemas import OCRRegionState
from backend.app.modules.m07_10_visual_teaching.enums import GroundingOutcome
from backend.app.modules.m07_10_visual_teaching.schemas import GroundingResult


class VisualGroundingEngine:
    """Locates real instructional targets from observed OCR regions without hardcoded coords."""

    def ground_from_ocr_regions(
        self,
        session_id: str,
        source_id: str,
        source_generation: int,
        frame_id: str,
        step_id: str,
        target_description: str,
        target_keywords: list[str],
        regions: list[OCRRegionState],
        prefer_top_region: bool = False,
    ) -> GroundingResult:
        """
        Input:
            session_id (str):
                Active learner session ID.
            source_id (str):
                Current screen or camera source ID.
            source_generation (int):
                Monotonic source-generation number.
            frame_id (str):
                Observed frame identifier backing these regions.
            step_id (str):
                Current practical step ID.
            target_description (str):
                Human-readable target phrase (e.g., "Animations tab", "cell B4").
            target_keywords (list[str]):
                Candidate phrases derived from the learning objective/expected action.
            regions (list[OCRRegionState]):
                Actual observed OCR bounding boxes from the current frame.
            prefer_top_region (bool):
                Optional tie-breaker when multiple matches exist (e.g., toolbar vs slide body).

        Processing:
            1. Validate regions are present and match active source generation.
            2. Score each region strictly by keyword overlap and recognition confidence.
            3. Return `TARGET_NOT_VISIBLE` when zero regions match (never fabricate coords!).
            4. Return `AMBIGUOUS` when multiple top-scoring candidates tie without tie-break.
            5. Return `GROUNDED` with the real observed bounding box when uniquely located.

        Output:
            GroundingResult:
                Typed grounding outcome with provenance and limitations.

        Edge Cases Considered:
            - Empty region lists yield `INSUFFICIENT_EVIDENCE` cleanly.
            - Stale regions from an earlier `source_generation` are ignored.
            - Never invents PowerPoint/Excel/camera coordinates when target is absent.
        """
        valid_regions = [
            r
            for r in regions
            if r.source_id == source_id and r.source_generation == source_generation
        ]
        if not valid_regions:
            return GroundingResult(
                session_id=session_id,
                source_id=source_id,
                source_generation=source_generation,
                frame_id=frame_id,
                step_id=step_id,
                target_description=target_description,
                visibility_status=GroundingOutcome.INSUFFICIENT_EVIDENCE,
                limitations=["No current-generation OCR regions available for visual grounding."],
            )

        terms = [t.strip().lower() for t in target_keywords if t.strip()]
        if not terms:
            terms = [w for w in target_description.lower().split() if len(w) >= 3]
        if not terms:
            return GroundingResult(
                session_id=session_id,
                source_id=source_id,
                source_generation=source_generation,
                frame_id=frame_id,
                step_id=step_id,
                target_description=target_description,
                visibility_status=GroundingOutcome.INSUFFICIENT_EVIDENCE,
                limitations=["Target description has insufficient tokens to ground."],
            )

        scored: list[tuple[float, OCRRegionState]] = []
        for reg in valid_regions:
            txt = reg.recognized_text.strip().lower()
            if not txt:
                continue
            hits = sum(1 for term in terms if term in txt)
            if hits == 0:
                continue
            exact_bonus = 0.25 if any(txt == term for term in terms) else 0.0
            score = hits + exact_bonus + (0.15 * reg.recognition_confidence)
            scored.append((score, reg))

        if not scored:
            return GroundingResult(
                session_id=session_id,
                source_id=source_id,
                source_generation=source_generation,
                frame_id=frame_id,
                step_id=step_id,
                target_description=target_description,
                visibility_status=GroundingOutcome.TARGET_NOT_VISIBLE,
                limitations=[f"Target '{target_description}' not visible in current observation."],
            )

        scored.sort(key=lambda pair: pair[0], reverse=True)
        top_score, top_reg = scored[0]
        tied = [reg for sc, reg in scored if abs(sc - top_score) < 0.08]

        if len(tied) > 1:
            if prefer_top_region:
                tied.sort(key=lambda r: r.region_bbox.y1)
                chosen = tied[0]
                return GroundingResult(
                    session_id=session_id,
                    source_id=source_id,
                    source_generation=source_generation,
                    frame_id=frame_id,
                    step_id=step_id,
                    target_description=target_description,
                    target_entity_id=chosen.region_id,
                    bounding_box=chosen.region_bbox,
                    grounding_method="OCR_TEXT_MATCH_TOP_TIEBREAK",
                    provider_name=chosen.provider_name,
                    model_version=chosen.model_version,
                    confidence=round(min(0.95, max(0.5, chosen.recognition_confidence)), 3),
                    evidence_references=[f"frame:{frame_id}", f"region:{chosen.region_id}"],
                    visibility_status=GroundingOutcome.GROUNDED,
                    ambiguity_status="RESOLVED_BY_SPATIAL_ORDER",
                )
            return GroundingResult(
                session_id=session_id,
                source_id=source_id,
                source_generation=source_generation,
                frame_id=frame_id,
                step_id=step_id,
                target_description=target_description,
                bounding_box=top_reg.region_bbox,
                grounding_method="OCR_TEXT_MATCH",
                provider_name=top_reg.provider_name,
                model_version=top_reg.model_version,
                confidence=round(min(0.7, top_reg.recognition_confidence), 3),
                evidence_references=[f"frame:{frame_id}"]
                + [f"candidate:{c.region_id}" for c in tied[:5]],
                visibility_status=GroundingOutcome.AMBIGUOUS,
                ambiguity_status="MULTIPLE_CANDIDATES_MATCH",
                limitations=[f"Found {len(tied)} similar matching regions."],
            )

        return GroundingResult(
            session_id=session_id,
            source_id=source_id,
            source_generation=source_generation,
            frame_id=frame_id,
            step_id=step_id,
            target_description=target_description,
            target_entity_id=top_reg.region_id,
            bounding_box=top_reg.region_bbox,
            grounding_method="OCR_TEXT_MATCH",
            provider_name=top_reg.provider_name,
            model_version=top_reg.model_version,
            confidence=round(min(0.98, max(0.45, top_reg.recognition_confidence)), 3),
            evidence_references=[f"frame:{frame_id}", f"region:{top_reg.region_id}"],
            visibility_status=GroundingOutcome.GROUNDED,
        )
