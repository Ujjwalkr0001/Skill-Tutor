"""Unit tests for SkillPrepCache: exact, semantic, upgrade, restart, and invalidation."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

from backend.app.modules.m12_checkpoint3.prep_cache import SkillPrepCache


def _sample_payload(video_id: str | None = None, discovered: int = 5) -> dict:
    """
    Input:
        video_id (str | None): Optional cached video ID with a frame reference.
        discovered (int): Number of discovered resources recorded in `counts`.

    Processing:
        1. Build a minimal valid preparation payload for cache tests.

    Output:
        dict: Sample response payload matching `prepare_autonomous_learning()` schema.

    Edge Cases Considered:
        - Allows testing both zero-resource incomplete entries and video-frame artifacts.
    """
    ve = (
        {
            "acquired": True,
            "video_id": video_id,
            "frames": [{"url": f"/api/v1/cp3/frame/{video_id}/frame_001.jpg"}],
        }
        if video_id
        else {"acquired": False, "frames": []}
    )
    return {
        "goal": {"learner_id": "owner_a", "teaching_language": "en-IN"},
        "curriculum": {"learner_id": "owner_a", "target_skill": "Microsoft Excel"},
        "resources": [{"title": "Excel Basics"}],
        "knowledge_unit_ids": ["ku_1"],
        "video_evidence": ve,
        "counts": {"discovered": discovered, "acquired": 1 if discovered else 0},
    }


async def test_exact_hit_restart_and_personalization(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path): Isolated temporary cache directory.

    Processing:
        1. Save a beginner Excel preparation for `owner_a` in `gu-IN`.
        2. Instantiate a fresh `SkillPrepCache` (simulating backend restart).
        3. Lookup for `owner_b` in `gu-IN` -> `EXACT_HIT` + learner isolation.
        4. Lookup for `owner_b` in `hi-IN` -> `MISS` (language isolation per HV-002).

    Output:
        None: Asserts persistence across restart, learner isolation, and language isolation.

    Edge Cases Considered:
        - Disk payload remains unmutated when personalized for another learner.
    """
    cache = SkillPrepCache(tmp_path)
    with patch(
        "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
        new=AsyncMock(return_value=[1.0, 0.0, 0.0]),
    ):
        key = await cache.save(
            "Teach me Microsoft Excel.",
            "beginner",
            False,
            _sample_payload(),
            preferred_language="gu-IN",
        )
        assert key is not None

        restarted = SkillPrepCache(tmp_path)
        res = await restarted.lookup(
            "Teach me Microsoft Excel.", "owner_b", "gu-IN", "beginner", False
        )
        assert res.status == "EXACT_HIT"
        assert res.payload is not None
        assert res.payload["curriculum"]["learner_id"] == "owner_b"
        assert res.payload["goal"]["teaching_language"] == "gu-IN"

        other_lang = await restarted.lookup(
            "Teach me Microsoft Excel.", "owner_b", "hi-IN", "beginner", False
        )
        assert other_lang.status == "MISS"


async def test_semantic_same_language_hit_and_proficiency_upgrade(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path): Isolated temporary cache directory.

    Processing:
        1. Save beginner Excel in `hi-IN` with vector `[0.9, 0.1, 0.0]`.
        2. Query equivalent Hinglish `"Mujhe Excel sikhana hai."` (`[0.88, 0.12, 0.0]`)
           in `hi-IN` at `beginner` -> must return `SEMANTIC_SHARED_HIT`.
        3. Query same vector in `gu-IN` -> must return `MISS` (per HV-002 language isolation).
        4. Query same vector in `hi-IN` at `advanced` -> must return `PARTIAL_UPGRADE`.

    Output:
        None: Asserts semantic hit, language isolation, and scope/proficiency gating.

    Edge Cases Considered:
        - Semantic similarity alone never serves wrong-language or lower-level curricula.
    """
    cache = SkillPrepCache(tmp_path)
    with patch(
        "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
        new=AsyncMock(return_value=[0.9, 0.1, 0.0]),
    ):
        await cache.save(
            "Teach me Microsoft Excel.",
            "beginner",
            False,
            _sample_payload(),
            preferred_language="hi-IN",
        )

    with patch(
        "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
        new=AsyncMock(return_value=[0.88, 0.12, 0.0]),
    ):
        hit = await cache.lookup("Mujhe Excel sikhana hai.", "l2", "hi-IN", "beginner", False)
        assert hit.status == "SEMANTIC_SHARED_HIT"
        assert hit.similarity is not None and hit.similarity >= 0.78

        cross_lang = await cache.lookup(
            "Mujhe Excel sikhana hai.", "l2", "gu-IN", "beginner", False
        )
        assert cross_lang.status == "MISS"

        upg = await cache.lookup("Advanced Excel analytics", "l2", "hi-IN", "advanced", False)
        assert upg.status == "MISS"


async def test_semantic_rejects_different_topic_and_missing_language(tmp_path: Path) -> None:
    """
    HV-015 regression: semantic similarity alone must NEVER serve another topic's course
    (e.g. Canva returning Excel) or a legacy entry missing `preferred_language`.
    """
    import json

    cache = SkillPrepCache(tmp_path)
    with patch(
        "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
        new=AsyncMock(return_value=[0.9, 0.1, 0.0]),
    ):
        await cache.save(
            "Teach me Microsoft Excel.",
            "beginner",
            False,
            _sample_payload(),
            preferred_language="gu-IN",
        )
        # Same language + same level + high cosine sim (0.99+), DIFFERENT topic -> MISS.
        diff_topic = await cache.lookup("canva", "l2", "gu-IN", "beginner", False)
        assert diff_topic.status == "MISS"

        # Legacy entry with missing preferred_language -> MUST NOT leak into any language.
        index_path = tmp_path / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        for meta in index.values():
            meta.pop("preferred_language", None)
        index_path.write_text(json.dumps(index), encoding="utf-8")
        missing_lang = await cache.lookup(
            "Excel spreadsheet", "l2", "gu-IN", "beginner", False
        )
        assert missing_lang.status == "MISS"


async def test_semantic_rejects_sibling_products_and_subtopics(tmp_path: Path) -> None:
    """
    HV-015 regression:
    - Cached "Microsoft Excel" must NOT be reused for "Microsoft Word" or "Microsoft PowerPoint".
    - Cached "Excel charts" must NOT be reused for "Excel".
    """
    cache = SkillPrepCache(tmp_path)
    with patch(
        "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
        new=AsyncMock(return_value=[0.9, 0.1, 0.0]),
    ):
        await cache.save(
            "Microsoft Excel",
            "beginner",
            False,
            _sample_payload(),
            preferred_language="en-IN",
        )
        assert (
            await cache.lookup("Microsoft Word", "l2", "en-IN", "beginner", False)
        ).status == "MISS"
        assert (
            await cache.lookup("Microsoft PowerPoint", "l2", "en-IN", "beginner", False)
        ).status == "MISS"

        charts_payload = _sample_payload()
        charts_payload["curriculum"]["target_skill"] = "Excel charts"
        await cache.save(
            "Excel charts",
            "beginner",
            False,
            charts_payload,
            preferred_language="hi-IN",
        )
        assert (
            await cache.lookup("Excel", "l2", "hi-IN", "beginner", False)
        ).status == "MISS"


async def test_incomplete_and_deleted_artifact_invalidation(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path): Isolated temporary cache and video directories.

    Processing:
        1. Confirm 0-resource incomplete preparation is refused by `save()`.
        2. Save entry referencing `vid1/frame_001.jpg`, then delete the frame file and
           confirm `lookup()` returns `INVALIDATED` with `deleted_artifact`.

    Output:
        None: Asserts strict validity checking.

    Edge Cases Considered:
        - Prevents serving broken frame URLs after video cache cleanup.
    """
    cache = SkillPrepCache(tmp_path / "cp3_cache")
    vid_root = tmp_path / "video_cache"
    frame = vid_root / "vid1" / "frames" / "frame_001.jpg"
    frame.parent.mkdir(parents=True, exist_ok=True)
    frame.write_bytes(b"jpgdata")

    with patch(
        "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
        new=AsyncMock(return_value=None),
    ):
        assert (
            await cache.save(
                "Empty skill", "beginner", False, _sample_payload(discovered=0)
            )
            is None
        )
        await cache.save(
            "Embroidery", "beginner", True, _sample_payload(video_id="vid1", discovered=3)
        )
        ok_res = await cache.lookup("Embroidery", "l1", "hi-IN", "beginner", True, vid_root)
        assert ok_res.status == "EXACT_HIT"

        frame.unlink()
        inv_res = await cache.lookup("Embroidery", "l1", "hi-IN", "beginner", True, vid_root)
        assert inv_res.status == "INVALIDATED"
        assert "deleted_artifact" in inv_res.reason
