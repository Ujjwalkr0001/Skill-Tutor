"""Guard the production desktop prompt surface against app-specific regressions."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LIVE_FILES = (
    ROOT / "backend/app/modules/m07_5_demo/router.py",
    ROOT / "backend/app/modules/m07_7_realtime_tutor/router.py",
    ROOT / "backend/app/modules/m07_8_live_conversation/incremental_tutor_stream.py",
    ROOT / "backend/app/modules/m12_checkpoint3/pedagogy.py",
    ROOT / "backend/app/modules/m12_checkpoint3/language_config.py",
)
APP_NAMES = ("powerpoint", "excel", "microsoft word", "chrome", "firefox", "vscode")
UI_LABELS = ("slide show", "animations", "transitions", "wrap text", "new slide")


def test_live_sources_have_no_app_or_ui_label_literals() -> None:
    for path in LIVE_FILES:
        source = path.read_text(encoding="utf-8").casefold()
        assert not any(name in source for name in APP_NAMES), path
        assert not any(label in source for label in UI_LABELS), path
        assert 'speaker="priya"' not in source
        assert 'speaker: str = "priya"' not in source


def test_language_prompt_preserves_visible_labels_without_examples() -> None:
    source = (ROOT / "backend/app/modules/m12_checkpoint3/language_config.py").read_text(
        encoding="utf-8"
    ).casefold()
    assert "preserve visible application ui labels exactly" in source
    assert "such as" not in source
