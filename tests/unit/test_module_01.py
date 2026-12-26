"""Comprehensive unit and API tests for Module 1: Project Foundation & Infrastructure."""

from __future__ import annotations

import logging
from io import StringIO

import httpx
import pytest
from backend.app.core.config import AppSettings, load_settings, validate_configuration
from backend.app.core.exceptions import (
    ConfigurationError,
    ProviderError,
    ProviderTimeoutError,
    ResourceNotFoundError,
)
from backend.app.core.logging import configure_logging, get_logger, redact_sensitive_data
from backend.app.main import application_lifespan, create_application
from backend.app.providers.factory import (
    create_llm_provider,
    create_stt_provider,
    create_tts_provider,
    create_vision_provider,
    initialize_providers,
)
from backend.app.providers.interfaces import (
    EmbeddingProvider,
    EmbeddingRequest,
    LLMProvider,
    LLMRequest,
    OCRProvider,
    OCRRequest,
    SpeechToTextProvider,
    STTRequest,
    TextToSpeechProvider,
    TranslationProvider,
    TranslationRequest,
    TTSRequest,
    VisionProvider,
    VisionRequest,
)
from backend.app.providers.mock import (
    MockEmbeddingProvider,
    MockLLMProvider,
    MockOCRProvider,
    MockSpeechToTextProvider,
    MockTextToSpeechProvider,
    MockTranslationProvider,
    MockVisionProvider,
)


def test_valid_configuration_defaults() -> None:
    """
    Input:
        None.

    Processing:
        1. Construct AppSettings with safe default development values.
        2. Pass settings through `validate_configuration()`.
        3. Assert key fields match expected defaults.

    Output:
        None: Test passes if default configuration is valid.

    Edge Cases Considered:
        - Confirms mock_mode=True and sarvam_api_key=None succeed together.
    """
    settings = validate_configuration(AppSettings(_env_file=None))
    assert settings.app_name == "HunarVerse AI"
    assert settings.port == 8000
    assert settings.mock_mode is True
    assert settings.ai_provider == "mock"


def test_invalid_port_raises_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Input:
        monkeypatch (pytest.MonkeyPatch):
            Pytest fixture for setting temporary environment variables.

    Processing:
        1. Set `PORT=99999` (outside valid TCP range 1..65535).
        2. Call `load_settings()` and expect ConfigurationError.

    Output:
        None: Test passes if ConfigurationError is raised.

    Edge Cases Considered:
        - Validates upper port boundary enforcement.
    """
    monkeypatch.setenv("PORT", "99999")
    with pytest.raises(ConfigurationError):
        load_settings()


def test_invalid_environment_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Input:
        monkeypatch (pytest.MonkeyPatch):
            Pytest fixture for temporary environment overrides.

    Processing:
        1. Set `ENVIRONMENT=invalid_env`.
        2. Call `load_settings()` and expect ConfigurationError.

    Output:
        None: Test passes if ConfigurationError is raised.

    Edge Cases Considered:
        - Rejects unrecognized environment names rather than silently accepting them.
    """
    monkeypatch.setenv("ENVIRONMENT", "invalid_env")
    with pytest.raises(ConfigurationError):
        load_settings()


def test_invalid_provider_selection_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Input:
        monkeypatch (pytest.MonkeyPatch):
            Pytest fixture for temporary environment overrides.

    Processing:
        1. Set `AI_PROVIDER=unknown_vendor`.
        2. Call `load_settings()` and expect ConfigurationError.

    Output:
        None: Test passes if ConfigurationError is raised.

    Edge Cases Considered:
        - Rejects unsupported provider identifiers at configuration load time.
    """
    monkeypatch.setenv("AI_PROVIDER", "unknown_vendor")
    with pytest.raises(ConfigurationError):
        load_settings()


def test_missing_credentials_allowed_in_mock_mode() -> None:
    """
    Input:
        None.

    Processing:
        1. Create AppSettings with `ai_provider='mock'`, `mock_mode=True`, and
           `sarvam_api_key=None`.
        2. Validate configuration and verify no error is raised.

    Output:
        None: Test passes if mock mode starts without credentials.

    Edge Cases Considered:
        - Supports offline development and CI without API keys.
    """
    settings = AppSettings(_env_file=None, ai_provider="mock", mock_mode=True, sarvam_api_key=None)
    validated = validate_configuration(settings)
    assert validated.mock_mode is True


def test_missing_credentials_for_real_provider_fails_clearly() -> None:
    """
    Input:
        None.

    Processing:
        1. Create AppSettings with `ai_provider='sarvam'`, `mock_mode=False`, and
           `sarvam_api_key=None`.
        2. Call `validate_configuration()` and expect ConfigurationError mentioning SARVAM_API_KEY.

    Output:
        None: Test passes if ConfigurationError is raised with a clear message.

    Edge Cases Considered:
        - Ensures real provider mode fails fast when credentials are missing.
    """
    settings = AppSettings(
        _env_file=None,
        ai_provider="sarvam",
        mock_mode=False,
        sarvam_api_key=None,
    )
    with pytest.raises(ConfigurationError, match="SARVAM_API_KEY"):
        validate_configuration(settings)


def test_environment_variable_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Input:
        monkeypatch (pytest.MonkeyPatch):
            Pytest fixture for setting temporary environment variables.

    Processing:
        1. Override `APP_NAME`, `ENVIRONMENT`, `PORT`, and `LOG_LEVEL` via monkeypatch.
        2. Call `load_settings()`.
        3. Assert normalized and overridden values are reflected.

    Output:
        None: Test passes if overrides take effect cleanly.

    Edge Cases Considered:
        - Verifies case normalization on `ENVIRONMENT` and `LOG_LEVEL`.
    """
    monkeypatch.setenv("APP_NAME", "HunarVerse Custom")
    monkeypatch.setenv("ENVIRONMENT", "Staging")
    monkeypatch.setenv("PORT", "8085")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = load_settings()
    assert settings.app_name == "HunarVerse Custom"
    assert settings.environment == "staging"
    assert settings.port == 8085
    assert settings.log_level == "DEBUG"


async def test_secret_values_excluded_from_public_responses_and_logs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Input:
        monkeypatch (pytest.MonkeyPatch):
            Pytest fixture for setting temporary environment variables.

    Processing:
        1. Set a dummy secret in `SARVAM_API_KEY`.
        2. Build the FastAPI app and call `/`, `/health`, and `/health/ready`.
        3. Verify the secret does not appear in any HTTP response body.
        4. Verify `redact_sensitive_data()` and logging filter redact secrets.

    Output:
        None: Test passes if secret never leaks in responses or logs.

    Edge Cases Considered:
        - Tests both API responses and structured log output for secret leakage.
    """
    secret = "sk-sarvam-super-secret-value-999"
    monkeypatch.setenv("SARVAM_API_KEY", secret)
    settings = validate_configuration(load_settings())
    app = create_application(settings)
    transport = httpx.ASGITransport(app=app)

    async with (
        application_lifespan(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        for path in ("/", "/health", "/health/ready"):
            resp = await client.get(path)
            assert resp.status_code == 200
            assert secret not in resp.text

    redacted = redact_sensitive_data(f"api_key={secret} token=abc123")
    assert secret not in redacted
    assert "[REDACTED]" in redacted

    configure_logging("INFO")
    app_logger = get_logger("test_secret")
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    for flt in logging.getLogger("hunarverse").handlers[0].filters:
        handler.addFilter(flt)
    app_logger.addHandler(handler)
    app_logger.info("Connecting with api_key=%s", secret)
    log_output = stream.getvalue()
    app_logger.removeHandler(handler)
    assert secret not in log_output
    assert "[REDACTED]" in log_output


def test_mock_provider_selection_and_interface_compatibility(
    mock_settings: AppSettings,
) -> None:
    """
    Input:
        mock_settings (AppSettings):
            Fixture providing mock-mode AppSettings.

    Processing:
        1. Initialize the full ProviderRegistry via `initialize_providers(mock_settings)`.
        2. Also call individual factory functions (`create_llm_provider`, etc.).
        3. Assert each returned object satisfies its runtime-checkable Protocol interface.

    Output:
        None: Test passes if all 7 mock providers match their interfaces.

    Edge Cases Considered:
        - Validates both registry initialization and standalone factory helpers.
    """
    registry = initialize_providers(mock_settings)
    assert registry.provider_mode == "mock"
    assert isinstance(registry.llm, LLMProvider)
    assert isinstance(registry.stt, SpeechToTextProvider)
    assert isinstance(registry.tts, TextToSpeechProvider)
    assert isinstance(registry.ocr, OCRProvider)
    assert isinstance(registry.vision, VisionProvider)
    assert isinstance(registry.embedding, EmbeddingProvider)
    assert isinstance(registry.translation, TranslationProvider)

    assert isinstance(create_llm_provider(mock_settings), MockLLMProvider)
    assert isinstance(create_stt_provider(mock_settings), MockSpeechToTextProvider)
    assert isinstance(create_tts_provider(mock_settings), MockTextToSpeechProvider)
    assert isinstance(create_vision_provider(mock_settings), MockVisionProvider)


async def test_deterministic_mock_responses() -> None:
    """
    Input:
        None.

    Processing:
        1. Invoke `generate`, `transcribe`, `synthesize`, `extract_text`,
           `analyze_image`, `embed`, and `translate` on mock providers twice.
        2. Assert outputs are identical across calls and marked `is_simulated=True`.
        3. Verify streaming methods yield non-empty chunks.

    Output:
        None: Test passes if all mock providers are deterministic and clearly simulated.

    Edge Cases Considered:
        - Verifies both batch and streaming async methods.
    """
    llm = MockLLMProvider()
    llm_req = LLMRequest(prompt="Explain tailoring stitches")
    llm_res_1 = await llm.generate(llm_req)
    llm_res_2 = await llm.generate(llm_req)
    assert llm_res_1 == llm_res_2
    assert llm_res_1.metadata.is_simulated is True
    assert "[SIMULATED" in llm_res_1.text
    llm_chunks = [chunk async for chunk in llm.stream_generate(llm_req)]
    assert len(llm_chunks) > 0

    stt = MockSpeechToTextProvider()
    stt_req = STTRequest(audio_bytes=b"fake-pcm-audio", language_code="hi-IN")
    stt_res = await stt.transcribe(stt_req)
    assert stt_res.detected_language == "hi-IN"
    assert stt_res.metadata.is_simulated is True
    stt_chunks = [chunk async for chunk in stt.stream_transcribe(stt_req)]
    assert len(stt_chunks) > 0

    tts = MockTextToSpeechProvider()
    tts_req = TTSRequest(text="Namaste", language_code="hi-IN")
    tts_res = await tts.synthesize(tts_req)
    assert len(tts_res.audio_bytes) > 0
    assert tts_res.metadata.is_simulated is True
    tts_chunks = [chunk async for chunk in tts.stream_synthesize(tts_req)]
    assert len(tts_chunks) > 0

    ocr = MockOCRProvider()
    ocr_res = await ocr.extract_text(OCRRequest(document_bytes=b"png-bytes"))
    assert ocr_res.metadata.is_simulated is True
    assert "[SIMULATED OCR]" in ocr_res.extracted_text

    vision = MockVisionProvider()
    vision_res = await vision.analyze_image(
        VisionRequest(image_bytes=b"img-bytes", prompt="Check stitch alignment")
    )
    assert vision_res.metadata.is_simulated is True
    assert "[SIMULATED VISION]" in vision_res.description

    embedding = MockEmbeddingProvider(dimensions=6)
    emb_res_1 = await embedding.embed(EmbeddingRequest(texts=["hello", "world"]))
    emb_res_2 = await embedding.embed(EmbeddingRequest(texts=["hello", "world"]))
    assert emb_res_1 == emb_res_2
    assert emb_res_1.dimensions == 6
    assert len(emb_res_1.embeddings) == 2

    translator = MockTranslationProvider()
    trans_res = await translator.translate(
        TranslationRequest(text="Hello", source_language="en-IN", target_language="hi-IN")
    )
    assert trans_res.metadata.is_simulated is True
    assert "en-IN->hi-IN" in trans_res.translated_text


def test_unsupported_provider_rejection() -> None:
    """
    Input:
        None.

    Processing:
        1. Configure AppSettings with `ai_provider='sarvam'`, `mock_mode=False`, and
           a dummy `sarvam_api_key` so config validation passes.
        2. Call `initialize_providers(settings)` and expect ConfigurationError.

    Output:
        None: Test passes if unimplemented real provider is rejected without silent fallback.

    Edge Cases Considered:
        - Confirms factory does not silently fall back to mock providers.
    """
    settings = AppSettings(
        _env_file=None,
        ai_provider="sarvam",
        mock_mode=False,
        sarvam_api_key="dummy-key-for-factory-test",
    )
    with pytest.raises(ConfigurationError, match="not yet implemented"):
        initialize_providers(settings)


async def test_simulated_provider_failure_and_timeout() -> None:
    """
    Input:
        None.

    Processing:
        1. Instantiate MockLLMProvider with `simulate_error=True` and assert ProviderError.
        2. Instantiate MockLLMProvider with `simulate_timeout=True` and assert ProviderTimeoutError.

    Output:
        None: Test passes if both simulated failure modes raise expected exceptions.

    Edge Cases Considered:
        - Verifies error and timeout simulation flags operate independently.
    """
    failing_llm = MockLLMProvider(simulate_error=True)
    with pytest.raises(ProviderError, match="Simulated failure"):
        await failing_llm.generate(LLMRequest(prompt="test"))

    timeout_llm = MockLLMProvider(simulate_timeout=True, simulated_delay_seconds=0.01)
    with pytest.raises(ProviderTimeoutError, match="Simulated timeout"):
        await timeout_llm.generate(LLMRequest(prompt="test"))


async def test_api_root_health_and_readiness_endpoints(async_client: httpx.AsyncClient) -> None:
    """
    Input:
        async_client (httpx.AsyncClient):
            Fixture providing an initialized in-process async HTTP client.

    Processing:
        1. Request `GET /`, `GET /health`, and `GET /health/ready`.
        2. Assert status codes, project name, health status, and Module 1 dependencies.
        3. Assert `X-Request-ID` header is generated and returned on every response.

    Output:
        None: Test passes if all endpoints behave as specified.

    Edge Cases Considered:
        - Confirms readiness reports only Module 1 dependencies
          (`configuration`, `provider_registry`).
    """
    root_resp = await async_client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.json()["name"] == "HunarVerse AI"
    assert root_resp.headers.get("X-Request-ID")

    health_resp = await async_client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"
    assert health_resp.headers.get("X-Request-ID")

    ready_resp = await async_client.get("/health/ready")
    assert ready_resp.status_code == 200
    ready_data = ready_resp.json()
    assert ready_data["status"] == "ready"
    assert ready_data["provider_mode"] == "mock"
    dep_names = {dep["name"] for dep in ready_data["dependencies"]}
    assert dep_names == {"configuration", "provider_registry"}


async def test_api_error_responses_and_no_stack_trace_leakage(mock_settings: AppSettings) -> None:
    """
    Input:
        mock_settings (AppSettings):
            Fixture providing mock-mode AppSettings.

    Processing:
        1. Build a test FastAPI app and add temporary routes raising ResourceNotFoundError
           and an unhandled RuntimeError.
        2. Call both routes via AsyncClient with `raise_app_exceptions=False`.
        3. Verify structured ErrorResponse fields (`error_code`, `message`, `request_id`)
           and confirm no traceback or internal exception text is leaked for 500 errors.

    Output:
        None: Test passes if error handling is consistent and safe.

    Edge Cases Considered:
        - Verifies both domain exceptions and unexpected internal exceptions.
    """
    app = create_application(mock_settings)

    @app.get("/_test/not-found")
    async def _raise_not_found() -> None:
        """
        Input:
            None.

        Processing:
            1. Raise ResourceNotFoundError for test verification.

        Output:
            None: Always raises ResourceNotFoundError.

        Edge Cases Considered:
            - Used strictly to test application exception handler formatting.
        """
        raise ResourceNotFoundError(
            message="Skill module not found.",
            details={"module_id": "mod-99"},
        )

    @app.get("/_test/crash")
    async def _raise_unexpected() -> None:
        """
        Input:
            None.

        Processing:
            1. Raise an unhandled RuntimeError with sensitive-looking internal text.

        Output:
            None: Always raises RuntimeError.

        Edge Cases Considered:
            - Used strictly to verify stack traces are not exposed to API clients.
        """
        raise RuntimeError("INTERNAL_DB_SECRET_TRACEBACK_DETAIL")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with (
        application_lifespan(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        not_found_resp = await client.get(
            "/_test/not-found", headers={"X-Request-ID": "req-test-123"}
        )
        assert not_found_resp.status_code == 404
        nf_body = not_found_resp.json()
        assert nf_body["error_code"] == "RESOURCE_NOT_FOUND"
        assert nf_body["message"] == "Skill module not found."
        assert nf_body["request_id"] == "req-test-123"
        assert nf_body["details"] == {"module_id": "mod-99"}

        crash_resp = await client.get("/_test/crash")
        assert crash_resp.status_code == 500
        crash_body = crash_resp.json()
        assert crash_body["error_code"] == "INTERNAL_SERVER_ERROR"
        assert crash_body["request_id"]
        assert "INTERNAL_DB_SECRET_TRACEBACK_DETAIL" not in crash_resp.text
        assert "Traceback" not in crash_resp.text
