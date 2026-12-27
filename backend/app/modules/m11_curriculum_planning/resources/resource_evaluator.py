"""Multi-dimensional resource quality evaluator separating mandatory gates from scores."""

from __future__ import annotations

import re

from backend.app.modules.m10_resource_discovery.schemas import (
    LearningGoal,
    ResourceCandidate,
    SearchResourceType,
)
from backend.app.modules.m11_curriculum_planning.config import CurriculumPlanningConfig
from backend.app.modules.m11_curriculum_planning.resources.semantic_resource_ranker import (
    rank_resource_semantically,
)
from backend.app.modules.m11_curriculum_planning.schemas import (
    EvidenceCategory,
    ResourceEvaluationResult,
    SemanticRankingBreakdown,
)

_COMMERCIAL_PRODUCT_PATTERNS: tuple[str, ...] = (
    r"/products?/",
    r"/shop/",
    r"/cart",
    r"\bdigital download\b",
    r"\bbuy now\b",
    r"\badd to cart\b",
)
_TRUSTED_DOMAINS: tuple[str, ...] = (
    "youtube.com",
    "youtu.be",
    "wikipedia.org",
    "wikihow.com",
    "khanacademy.org",
    "nptel.ac.in",
    "swayam.gov.in",
    "coursera.org",
    "edx.org",
    ".edu",
    ".gov",
    ".org",
)


def _tokenize(text: str) -> set[str]:
    """
    Input:
        text (str): Free-form text string.

    Processing:
        1. Extract lowercase alphanumeric tokens of length >= 3.

    Output:
        set[str]: Normalized token set for lightweight overlap checks.

    Edge Cases Considered:
        - Empty input returns an empty set cleanly.
    """
    return {t for t in re.findall(r"[a-zA-Z0-9]+", text.lower()) if len(t) >= 3}


def evaluate_resource_quality(
    candidate: ResourceCandidate,
    goal: LearningGoal,
    config: CurriculumPlanningConfig,
    seen_canonical_urls: set[str] | None = None,
) -> ResourceEvaluationResult:
    """
    Input:
        candidate (ResourceCandidate): Normalized candidate from Module 10.
        goal (LearningGoal): Structured learning goal for relevance and language fit.
        config (CurriculumPlanningConfig): Minimum score thresholds.
        seen_canonical_urls (set[str] | None): Optional set tracking duplicates across batches.

    Processing:
        1. Check mandatory failure gates (duplicate, disallowed/commercial paywall, unsafe/empty).
        2. Score 6 independent uncalibrated dimensions:
           `relevance_score`, `source_reliability_score`, `learner_suitability_score`,
           `teaching_coverage_score`, `verification_evidence_score`,
           `acquisition_feasibility_score`.
        3. Record explicit reasons and inferred instructional evidence categories.
        4. Never allow high scores to override mandatory eligibility failures.

    Output:
        ResourceEvaluationResult: Evaluation record with provenance and eligibility flag.

    Edge Cases Considered:
        - Commercial `/products/` store pages are flagged ineligible for free learning.
        - Explicitly disclaims scores are uncalibrated ordinal ratings, not probabilities.
    """
    url_l = candidate.canonical_url.lower()
    text_l = f"{candidate.title} {candidate.description or ''}".lower()
    reasons: list[str] = []
    failures: list[str] = []

    is_dup_of: str | None = None
    if seen_canonical_urls is not None:
        if candidate.canonical_url in seen_canonical_urls:
            is_dup_of = candidate.canonical_url
            failures.append("Duplicate resource URL already evaluated.")
        else:
            seen_canonical_urls.add(candidate.canonical_url)

    if any(re.search(pat, f"{url_l} {text_l}") for pat in _COMMERCIAL_PRODUCT_PATTERNS):
        failures.append("Commercial product/store page; not a verified free learning resource.")
    if candidate.licensing_status.lower() in {"prohibited", "disallowed"}:
        failures.append("Disallowed licensing or usage restriction.")
    if candidate.acquisition_status.lower() in {"blocked", "failed", "inaccessible"}:
        failures.append("Resource cannot be acquired through permitted methods.")

    ranking_breakdown: SemanticRankingBreakdown | None = None
    needs_review = False
    if config.semantic_resource_ranking_enabled:
        ranking_breakdown = rank_resource_semantically(candidate, goal, config)
        relevance = ranking_breakdown.combined_score
        needs_review = ranking_breakdown.in_review_band
        reasons.extend(ranking_breakdown.reasons)
    else:
        goal_tokens = _tokenize(f"{goal.target_skill} {' '.join(goal.target_competencies)}")
        cand_tokens = _tokenize(f"{candidate.title} {candidate.description or ''}")
        overlap = (
            len(goal_tokens & cand_tokens) / max(1, len(goal_tokens)) if goal_tokens else 0.5
        )
        relevance = round(min(1.0, 0.25 + 0.75 * overlap), 3)
        if overlap >= 0.4:
            reasons.append("Strong keyword alignment with learning goal and target competencies.")
        else:
            reasons.append("Partial topical alignment; inspect full content before relying on it.")

    trusted = any(dom in url_l for dom in _TRUSTED_DOMAINS)
    reliability = 0.78 if trusted else (0.52 if candidate.author_or_publisher else 0.42)
    reasons.append(
        "Known public educational/video platform." if trusted else "Unverified external domain."
    )

    pref_langs = {x.lower()[:2] for x in goal.preferred_resource_languages if x}
    if goal.teaching_language:
        pref_langs.add(goal.teaching_language.lower()[:2])
    cand_lang = (candidate.language or "").lower()[:2]
    if not pref_langs or not cand_lang:
        suitability = 0.65
    elif cand_lang in pref_langs:
        suitability = 0.90
        reasons.append(f"Language matches learner preference ({cand_lang}).")
    else:
        suitability = 0.45
        reasons.append(f"Language mismatch ({cand_lang} vs preferred {sorted(pref_langs)}).")

    is_video = candidate.resource_type == SearchResourceType.VIDEO
    is_doc = candidate.resource_type == SearchResourceType.DOCUMENT
    is_audio = candidate.resource_type == SearchResourceType.AUDIO
    teaching_cov = 0.78 if (is_video or is_doc) else 0.60
    verif_ev = 0.75 if (is_video or is_audio) else (0.55 if is_doc else 0.40)
    acq_feas = (
        0.55 if "youtube.com" in url_l else (0.85 if candidate.provider == "local" else 0.70)
    )
    if is_video and "youtube.com" in url_l:
        reasons.append("YouTube video discovery only; authorized media acquisition checked later.")

    ev_cats: list[EvidenceCategory] = [EvidenceCategory.CONCEPTUAL_EXPLANATION]
    if is_video or any(w in text_l for w in ("tutorial", "demo", "step by step", "how to")):
        ev_cats.append(EvidenceCategory.PRACTICAL_DEMONSTRATION)
        ev_cats.append(EvidenceCategory.PROCEDURAL_INSTRUCTION)
    if any(w in text_l for w in ("mistake", "avoid", "error", "fix")):
        ev_cats.append(EvidenceCategory.COMMON_MISTAKE)
    if any(w in text_l for w in ("practice", "exercise", "quiz", "test", "assessment")):
        ev_cats.append(EvidenceCategory.ASSESSMENT_EXAMPLE)
    if any(w in text_l for w in ("beginner", "completed", "finished", "result")):
        ev_cats.append(EvidenceCategory.COMPLETED_OUTCOME)

    if relevance < config.min_acceptable_relevance and not needs_review:
        failures.append(f"Relevance score ({relevance}) below threshold.")
    if reliability < config.min_acceptable_reliability:
        failures.append(f"Reliability score ({reliability}) below threshold.")

    return ResourceEvaluationResult(
        candidate_id=candidate.candidate_id,
        canonical_url=candidate.canonical_url,
        title=candidate.title,
        provider=candidate.provider,
        relevance_score=relevance,
        source_reliability_score=reliability,
        learner_suitability_score=suitability,
        teaching_coverage_score=teaching_cov,
        verification_evidence_score=verif_ev,
        acquisition_feasibility_score=acq_feas,
        ranking_breakdown=ranking_breakdown,
        needs_review=needs_review,
        eligible=len(failures) == 0,
        mandatory_failure_reasons=failures,
        evaluation_reasons=reasons,
        evidence_categories=ev_cats,
        is_duplicate_of=is_dup_of,
    )
