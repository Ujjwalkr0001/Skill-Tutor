"""Unit tests for SkillPrepCache: exact, semantic, topic/level/language isolation, and invalidation."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from backend.app.modules.m12_checkpoint3.prep_cache import SkillPrepCache


def _sample_payload(video_id: str | None = None, discovered: int = 5) -> dict:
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
    cache = SkillPrepCache(tmp_path)
    with (
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
            new=AsyncMock(return_value=[1.0, 0.0, 0.0]),
        ),
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._extract_canonical_topic",
            new=AsyncMock(return_value="excel"),
        ),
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


async def test_semantic_same_topic_level_language_and_isolation(tmp_path: Path) -> None:
    cache = SkillPrepCache(tmp_path)
    with (
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
            new=AsyncMock(return_value=[0.9, 0.1, 0.0]),
        ),
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._extract_canonical_topic",
            new=AsyncMock(return_value="excel"),
        ),
    ):
        await cache.save(
            "Teach me Microsoft Excel.",
            "beginner",
            False,
            _sample_payload(),
            preferred_language="hi-IN",
        )
        # Same topic, level, language -> SEMANTIC_SHARED_HIT
        hit = await cache.lookup("Mujhe Excel sikhana hai.", "l2", "hi-IN", "beginner", False)
        assert hit.status == "SEMANTIC_SHARED_HIT"
        assert hit.similarity is not None and hit.similarity >= 0.78

        # Different language -> MISS
        cross_lang = await cache.lookup(
            "Mujhe Excel sikhana hai.", "l2", "gu-IN", "beginner", False
        )
        assert cross_lang.status == "MISS"

        # Different level -> MISS
        diff_level = await cache.lookup("Advanced Excel", "l2", "hi-IN", "advanced", False)
        assert diff_level.status == "MISS"


async def test_semantic_rejects_different_products_subtopics_and_missing_canonical(
    tmp_path: Path,
) -> None:
    cache = SkillPrepCache(tmp_path)
    topic_map = {
        "canva": "canva",
        "microsoft excel": "excel",
        "microsoft word": "word",
        "excel charts": "excel charts",
        "excel": "excel",
        "excel spreadsheet": "excel",
    }

    async def _fake_topic(goal: str) -> str | None:
        return topic_map.get(goal.strip().lower())

    with (
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
            new=AsyncMock(return_value=[0.9, 0.1, 0.0]),
        ),
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._extract_canonical_topic",
            side_effect=_fake_topic,
        ),
    ):
        await cache.save(
            "Microsoft Excel",
            "beginner",
            False,
            _sample_payload(),
            preferred_language="en-IN",
        )
        assert (await cache.lookup("canva", "l2", "en-IN", "beginner", False)).status == "MISS"
        assert (
            await cache.lookup("Microsoft Word", "l2", "en-IN", "beginner", False)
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
        assert (await cache.lookup("Excel", "l2", "hi-IN", "beginner", False)).status == "MISS"

        # Legacy entry lacking canonical_topic -> MUST be a MISS.
        index_path = tmp_path / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        for meta in index.values():
            meta.pop("canonical_topic", None)
            meta.pop("preferred_language", None)
        index_path.write_text(json.dumps(index), encoding="utf-8")
        assert (
            await cache.lookup("Excel spreadsheet", "l2", "en-IN", "beginner", False)
        ).status == "MISS"


async def test_semantic_supports_hindi_gujarati_and_tamil_scripts(tmp_path: Path) -> None:
    cache = SkillPrepCache(tmp_path)
    script_goals = {
        "मुझे एक्सेल सीखना है": "excel",
        "મારે એક્સેલ શીખવું છે": "excel",
        "எனக்கு எக்ஸெல் கற்றுக்கொள்ள வேண்டும்": "excel",
    }

    async def _fake_topic(goal: str) -> str | None:
        return script_goals.get(goal.strip())

    with (
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
            new=AsyncMock(return_value=[0.9, 0.1, 0.0]),
        ),
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._extract_canonical_topic",
            side_effect=_fake_topic,
        ),
    ):
        for lang, goal in (
            ("hi-IN", "मुझे एक्सेल सीखना है"),
            ("gu-IN", "મારે એક્સેલ શીખવું છે"),
            ("ta-IN", "எனக்கு எக்ஸெல் கற்றுக்கொள்ள வேண்டும்"),
        ):
            await cache.save(goal, "beginner", False, _sample_payload(), preferred_language=lang)
            hit = await cache.lookup(goal, "l2", lang, "beginner", False)
            assert hit.status == "EXACT_HIT"

        # Extraction failure -> safe MISS
        with patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._extract_canonical_topic",
            new=AsyncMock(return_value=None),
        ):
            miss = await cache.lookup("अज्ञात विषय", "l2", "hi-IN", "beginner", False)
            assert miss.status == "MISS"
            assert miss.reason == "canonical_topic_unavailable"


async def test_incomplete_and_deleted_artifact_invalidation(tmp_path: Path) -> None:
    cache = SkillPrepCache(tmp_path / "cp3_cache")
    vid_root = tmp_path / "video_cache"
    frame = vid_root / "vid1" / "frames" / "frame_001.jpg"
    frame.parent.mkdir(parents=True, exist_ok=True)
    frame.write_bytes(b"jpgdata")

    with (
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._embed_goal_optional",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "backend.app.modules.m12_checkpoint3.prep_cache._extract_canonical_topic",
            new=AsyncMock(return_value=None),
        ),
    ):
        assert (
            await cache.save(
                "Empty skill", "beginner", False, _sample_payload(discovered=0)
            )
            is None
        )
        await cache.save(
            "Embroidery",
            "beginner",
            True,
            _sample_payload(video_id="vid1", discovered=3),
            preferred_language="hi-IN",
        )
        ok_res = await cache.lookup("Embroidery", "l1", "hi-IN", "beginner", True, vid_root)
        assert ok_res.status == "EXACT_HIT"

        frame.unlink()
        inv_res = await cache.lookup("Embroidery", "l1", "hi-IN", "beginner", True, vid_root)
        assert inv_res.status == "INVALIDATED"
        assert "deleted_artifact" in inv_res.reason
