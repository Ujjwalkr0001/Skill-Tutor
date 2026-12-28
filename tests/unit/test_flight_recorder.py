"""Flight recorder writes ordered, readable, redacted turn blocks."""

from backend.app.modules.m07_5_demo import flight_recorder as recorder


def test_session_turn_blocks_and_secret_redaction(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TUTOR_DIAG_TRACE", "true")
    monkeypatch.setenv("SARVAM_API_KEY", "private-test-key-123")
    recorder._turns.clear()
    recorder.startup()
    recorder.record("lesson/session", "turn-a", "llm", at_ms=1200, raw_response="private-test-key-123", audio_base64="must-not-appear")
    recorder.record("lesson/session", "turn-a", "speech_end", at_ms=1000, speech_end_wall_ms=1000)
    recorder.record("lesson/session", "turn-b", "caption", at_ms=1400, text="Try the visible step.")
    contents = (tmp_path / "reports/flow/lesson_session.log").read_text(encoding="utf-8")
    assert "===== TURN turn-a =====" in contents
    assert "===== TURN turn-b =====" in contents
    assert contents.index("speech_end") < contents.index("| llm")
    assert "+200.0 ms" in contents
    assert "private-test-key-123" not in contents
    assert "must-not-appear" not in contents
    assert "[REDACTED]" in contents


def test_overlay_telemetry_without_turn_id_is_accepted(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.app.modules.m07_5_demo.router import router

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TUTOR_DIAG_TRACE", "true")
    recorder._turns.clear()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.post("/api/v1/demo/flow-event", data={
            "session_id": "test_session", "event": "capture_picker", "details": "{}",
        })
    assert response.status_code == 200
    assert "capture_picker" in (tmp_path / "reports/flow/test_session.log").read_text(encoding="utf-8")
