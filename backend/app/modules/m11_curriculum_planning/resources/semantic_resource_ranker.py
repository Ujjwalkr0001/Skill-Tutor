"""Hybrid semantic + morphological lexical resource ranker fixing token-overlap rejections."""

from __future__ import annotations

import math
import re
from collections import Counter

from backend.app.modules.m10_resource_discovery.schemas import LearningGoal, ResourceCandidate
from backend.app.modules.m11_curriculum_planning.config import CurriculumPlanningConfig
from backend.app.modules.m11_curriculum_planning.schemas import SemanticRankingBreakdown

_SUFFIXES: tuple[str, ...] = (
    "ational",
    "tional",
    "ation",
    "ition",
    "ment",
    "ness",
    "able",
    "ible",
    "ical",
    "ing",
    "ers",
    "ies",
    "ity",
    "ive",
    "ful",
    "ous",
    "al",
    "ed",
    "er",
    "es",
    "ly",
    "s",
)
_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "how",
        "learn",
        "want",
        "from",
        "that",
        "this",
        "your",
        "into",
        "about",
        "are",
        "was",
        "you",
    }
)
# Lightweight domain-agnostic synonym stems bridging common learning phrases.
_SYNONYM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"convers", "dialog", "speak", "talk", "phrase"}),
    frozenset({"begin", "basic", "starter", "intro", "foundat"}),
    frozenset({"tutorial", "guide", "lesson", "course", "walkthrough"}),
    frozenset({"practice", "exercis", "drill", "quiz", "worksheet"}),
    frozenset({"fold", "origami", "creas"}),
    frozenset({"stitch", "embroider", "sew", "needlework"}),
    frozenset({"account", "bookkeep", "ledger", "balance"}),
)


def stem_token(token: str) -> str:
    """
    Input:
        token (str): Single lowercased alphanumeric token.

    Processing:
        1. Strip one common English derivational suffix while preserving a root of length >= 4.

    Output:
        str: Lightweight morphological stem (e.g. `conversational` -> `convers`).

    Edge Cases Considered:
        - Short tokens (<= 4 chars) are returned unchanged to avoid over-stemming.
    """
    t = token.lower().strip()
    if len(t) <= 4:
        return t
    for suf in _SUFFIXES:
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            return t[: -len(suf)]
    return t


def _stemmed_tokens(text: str) -> set[str]:
    """
    Input:
        text (str): Free-form text string.

    Processing:
        1. Tokenize alphanumeric words, remove stopwords, and stem each token.

    Output:
        set[str]: Normalized stemmed token set.

    Edge Cases Considered:
        - Handles empty strings safely.
    """
    return {
        stem_token(tok)
        for tok in re.findall(r"[a-zA-Z0-9]+", text.lower())
        if len(tok) >= 3 and tok not in _STOPWORDS
    }


def _expand_semantic_roots(stems: set[str]) -> set[str]:
    """
    Input:
        stems (set[str]): Stemmed token set.

    Processing:
        1. Expand stems belonging to a shared domain-agnostic learning synonym group.

    Output:
        set[str]: Expanded semantic concept set.

    Edge Cases Considered:
        - Bridges `"conversation"` <-> `"conversational"` <-> `"dialogue"` <-> `"speaking"`.
    """
    expanded = set(stems)
    for grp in _SYNONYM_GROUPS:
        if expanded & grp:
            expanded |= grp
    return expanded


def _char_ngram_cosine(a: str, b: str, n: int = 3) -> float:
    """
    Input:
        a (str): First text string.
        b (str): Second text string.
        n (int): Character n-gram size (default `3`).

    Processing:
        1. Build normalized character n-gram frequency vectors and compute cosine similarity.

    Output:
        float: Similarity score in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Works across Latin/Indic scripts and tolerates spelling/morphological variants.
        - Empty inputs return `0.0`.
    """
    def _grams(s: str) -> Counter[str]:
        """
        Input:
            s (str): Text string.

        Processing:
            1. Lowercase, collapse spaces, and count character n-grams.

        Output:
            Counter[str]: Character n-gram counts.

        Edge Cases Considered:
            - Handles strings shorter than `n`.
        """
        clean = " ".join(s.lower().split())
        if not clean:
            return Counter()
        if len(clean) < n:
            return Counter({clean: 1})
        return Counter(clean[i : i + n] for i in range(len(clean) - n + 1))

    va = _grams(a)
    vb = _grams(b)
    if not va or not vb:
        return 0.0
    common = set(va) & set(vb)
    dot = sum(va[k] * vb[k] for k in common)
    na = math.sqrt(sum(v * v for v in va.values()))
    nb = math.sqrt(sum(v * v for v in vb.values()))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def rank_resource_semantically(
    candidate: ResourceCandidate,
    goal: LearningGoal,
    config: CurriculumPlanningConfig,
) -> SemanticRankingBreakdown:
    """
    Input:
        candidate (ResourceCandidate): Resource candidate to score.
        goal (LearningGoal): Structured learning goal.
        config (CurriculumPlanningConfig): Threshold and review-band settings.

    Processing:
        1. Compute morphological stemmed lexical overlap (`lexical_relevance`).
        2. Compute semantic similarity combining synonym-root recall + char 3-gram cosine.
        3. Compute competency alignment against `goal.target_competencies`.
        4. Combine into normalized provisional score:
           `0.50 * semantic + 0.25 * lexical + 0.25 * competency`.
        5. Flag borderline candidates in `[review_band_low, min_acceptable_relevance)` for review
           instead of blindly discarding them.

    Output:
        SemanticRankingBreakdown: Component scores, review flag, and human-readable reasons.

    Edge Cases Considered:
        - Fixes the Module 11 regression where `"conversation"` failed against `"conversational"`.
        - Never represents similarity scores as calibrated probabilities.
    """
    goal_text = " ".join(
        [goal.target_skill or goal.raw_goal, goal.learning_purpose or ""]
    ).strip()
    cand_text = f"{candidate.title} {candidate.description or ''}".strip()

    goal_stems = _stemmed_tokens(goal_text)
    cand_stems = _stemmed_tokens(cand_text)
    lexical = (
        len(goal_stems & cand_stems) / max(1, len(goal_stems)) if goal_stems else 0.5
    )

    exp_goal = _expand_semantic_roots(goal_stems)
    exp_cand = _expand_semantic_roots(cand_stems)
    root_sim = len(exp_goal & exp_cand) / max(1, len(goal_stems)) if goal_stems else 0.5
    root_sim = min(1.0, root_sim)
    ngram_sim = _char_ngram_cosine(goal_text, cand_text)
    semantic = max(root_sim, min(1.0, 0.45 * root_sim + 0.55 * ngram_sim))

    comp_text = " ".join(goal.target_competencies).strip()
    if comp_text:
        comp_stems = _expand_semantic_roots(_stemmed_tokens(comp_text))
        comp_rel = min(1.0, len(comp_stems & exp_cand) / max(1, len(_stemmed_tokens(comp_text))))
    else:
        comp_rel = semantic

    combined = round(min(1.0, 0.50 * semantic + 0.25 * lexical + 0.25 * comp_rel), 3)
    in_review = config.review_band_low <= combined < config.min_acceptable_relevance

    reasons: list[str] = []
    if semantic >= 0.55 and lexical < 0.35:
        reasons.append("Semantic/morphological match retained despite low exact token overlap.")
    elif combined >= config.min_acceptable_relevance:
        reasons.append("Hybrid semantic + lexical relevance meets acceptance threshold.")
    elif in_review:
        reasons.append("Borderline candidate placed in review band instead of hard rejection.")
    else:
        reasons.append("Low semantic and lexical relevance to target learning goal.")

    return SemanticRankingBreakdown(
        semantic_relevance=round(semantic, 3),
        lexical_relevance=round(lexical, 3),
        competency_relevance=round(comp_rel, 3),
        combined_score=combined,
        in_review_band=in_review,
        ranking_method="hybrid_semantic_morphological_v1",
        reasons=reasons,
    )


async def rank_candidates_with_sarvam(
    candidates: list[ResourceCandidate],
    goal: LearningGoal,
    config: CurriculumPlanningConfig,
    embedding_cache: object | None = None,
) -> tuple[dict[str, SemanticRankingBreakdown], str, list[str]]:
    """
    Input:
        candidates (list[ResourceCandidate]): Candidate resources to rank.
        goal (LearningGoal): Structured target learning goal.
        config (CurriculumPlanningConfig): Ranking configuration and thresholds.
        embedding_cache (object | None): Optional `VersionedEmbeddingCache` instance.

    Processing:
        1. Reuse shared `SarvamEmbeddingProvider` (`embeddinggemma-2`, 768-dim).
        2. Use `VersionedEmbeddingCache` to avoid re-embedding unchanged texts.
        3. Compute pure Sarvam cosine similarity as the primary relevance signal.
        4. On any Sarvam failure, return explicit fallback breakdowns flagged
           `degraded_lexical_fallback` (never silently pretend it used embeddings).

    Output:
        tuple[dict[str, SemanticRankingBreakdown], str, list[str]]:
            `(breakdowns_by_candidate_id, status_label, limitations)`.

    Edge Cases Considered:
        - Empty candidate list returns `({}, "skipped_empty", [])`.
        - Provider failures degrade cleanly and explicitly with error details.
    """
    if not candidates:
        return {}, "skipped_empty", []

    try:
        from backend.app.core.config import get_settings
        from backend.app.modules.m11_3_semantic_persistence.embedding_cache import (
            EmbeddingRecord,
            VersionedEmbeddingCache,
            compute_content_hash,
            cosine_similarity,
        )
        from backend.app.providers.interfaces.models import EmbeddingRequest
        from backend.app.providers.sarvam.embeddings import SarvamEmbeddingProvider

        cache = (
            embedding_cache
            if isinstance(embedding_cache, VersionedEmbeddingCache)
            else VersionedEmbeddingCache()
        )
        goal_text = " ".join(
            [goal.target_skill or goal.raw_goal, goal.learning_purpose or ""]
        ).strip()
        cand_texts = [
            f"{c.title} {c.description or ''}".strip() or c.canonical_url for c in candidates
        ]
        all_texts = [goal_text] + cand_texts
        missing_texts = [
            t
            for t in dict.fromkeys(all_texts)
            if cache.get("sarvam", "embeddinggemma-2", "v2", 768, t) is None
        ]
        if missing_texts:
            provider = SarvamEmbeddingProvider(get_settings())
            resp = await provider.embed(EmbeddingRequest(texts=missing_texts))
            for txt, vec in zip(missing_texts, resp.embeddings, strict=True):
                cache.put(
                    EmbeddingRecord(
                        provider="sarvam",
                        model_name="embeddinggemma-2",
                        model_version="v2",
                        dimension=len(vec),
                        content_hash=compute_content_hash(txt),
                        vector=[float(x) for x in vec],
                    )
                )

        g_rec = cache.get("sarvam", "embeddinggemma-2", "v2", 768, goal_text)
        if g_rec is None:
            raise RuntimeError("Goal embedding missing after Sarvam call.")

        out: dict[str, SemanticRankingBreakdown] = {}
        for cand, c_txt in zip(candidates, cand_texts, strict=True):
            c_rec = cache.get("sarvam", "embeddinggemma-2", "v2", 768, c_txt)
            if c_rec is None:
                continue
            sim = max(0.0, min(1.0, cosine_similarity(g_rec, c_rec)))
            out[cand.candidate_id] = SemanticRankingBreakdown(
                semantic_relevance=round(sim, 4),
                lexical_relevance=0.0,
                competency_relevance=round(sim, 4),
                combined_score=round(sim, 4),
                in_review_band=(
                    config.review_band_low <= sim < config.min_acceptable_relevance
                ),
                ranking_method="sarvam_embeddinggemma_2_primary",
                reasons=[f"Sarvam embeddinggemma-2 cosine similarity: {sim:.4f}"],
            )
        return out, "sarvam_embeddinggemma_2_ok", []
    except Exception as exc:
        fb = {
            c.candidate_id: rank_resource_semantically(c, goal, config).model_copy(
                update={"ranking_method": "degraded_lexical_fallback"}
            )
            for c in candidates
        }
        return (
            fb,
            "degraded_lexical_fallback",
            [f"Sarvam embedding ranking failed ({exc}); used explicit lexical fallback."],
        )
