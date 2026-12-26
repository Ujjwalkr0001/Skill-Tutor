"""Deterministic mock AI provider implementations for offline testing and dev."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from backend.app.core.exceptions import ProviderError, ProviderTimeoutError
from backend.app.providers.interfaces.models import (
    EmbeddingRequest,
    EmbeddingResponse,
    LLMRequest,
    LLMResponse,
    OCRRequest,
    OCRResponse,
    ProviderMetadata,
    STTRequest,
    STTResponse,
    TranslationRequest,
    TranslationResponse,
    TTSRequest,
    TTSResponse,
    VisionRequest,
    VisionResponse,
)


class _BaseMockProvider:
    """Shared simulation controls for deterministic mock providers."""

    def __init__(
        self,
        model_name: str,
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated model identifier reported in response metadata.
            simulated_delay_seconds (float):
                Optional artificial async sleep duration in seconds.
            simulate_error (bool):
                When True, provider calls raise ProviderError.
            simulate_timeout (bool):
                When True, provider calls raise ProviderTimeoutError.

        Processing:
            1. Store simulation configuration flags and model identifier.

        Output:
            None: Initializes the mock provider base state.

        Edge Cases Considered:
            - Clamps negative delay values to 0.0 to avoid ValueError in asyncio.sleep.
        """
        self._model_name = model_name
        self._simulated_delay_seconds = max(0.0, simulated_delay_seconds)
        self._simulate_error = simulate_error
        self._simulate_timeout = simulate_timeout

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the constant identifier 'mock'.

        Output:
            str:
                Provider name string 'mock'.

        Edge Cases Considered:
            - Always returns a non-empty string identifying simulated execution.
        """
        return "mock"

    def _metadata(self) -> ProviderMetadata:
        """
        Input:
            None.

        Processing:
            1. Construct ProviderMetadata with provider_name='mock', the configured
               model_name, and is_simulated=True.

        Output:
            ProviderMetadata:
                Metadata marking the response as simulated.

        Edge Cases Considered:
            - Guarantees callers can always distinguish mock outputs from real inference.
        """
        return ProviderMetadata(
            provider_name=self.provider_name,
            model_name=self._model_name,
            is_simulated=True,
        )

    async def _simulate_behavior(self, capability: str) -> None:
        """
        Input:
            capability (str):
                Name of the AI capability being invoked (e.g., 'llm', 'stt').

        Processing:
            1. Sleep for `simulated_delay_seconds` if greater than zero.
            2. Raise ProviderTimeoutError if `simulate_timeout` is enabled.
            3. Raise ProviderError if `simulate_error` is enabled.

        Output:
            None: Completes normally unless a simulated failure is configured.

        Edge Cases Considered:
            - Timeout check runs before generic error check when both are set.
        """
        if self._simulated_delay_seconds > 0.0:
            await asyncio.sleep(self._simulated_delay_seconds)

        if self._simulate_timeout:
            raise ProviderTimeoutError(
                message=f"Simulated timeout in mock {capability} provider.",
                details={"provider": "mock", "capability": capability},
            )

        if self._simulate_error:
            raise ProviderError(
                message=f"Simulated failure in mock {capability} provider.",
                details={"provider": "mock", "capability": capability},
            )


class MockLLMProvider(_BaseMockProvider):
    """Deterministic mock implementation of LLMProvider."""

    def __init__(
        self,
        model_name: str = "mock-llm-v1",
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated LLM identifier.
            simulated_delay_seconds (float):
                Optional delay before returning output.
            simulate_error (bool):
                Whether to raise ProviderError on invocation.
            simulate_timeout (bool):
                Whether to raise ProviderTimeoutError on invocation.

        Processing:
            1. Delegate initialization to _BaseMockProvider.

        Output:
            None: Initializes MockLLMProvider.

        Edge Cases Considered:
            - Provides safe defaults for zero-config test instantiation.
        """
        super().__init__(model_name, simulated_delay_seconds, simulate_error, simulate_timeout)

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Input:
            request (LLMRequest):
                Typed LLM generation request containing prompt and parameters.

        Processing:
            1. Run _simulate_behavior('llm') to apply delays or simulated failures.
            2. Construct a deterministic simulated response echoing a prompt summary.
            3. Return LLMResponse with simulated metadata.

        Output:
            LLMResponse:
                Deterministic simulated text response with is_simulated=True.

        Edge Cases Considered:
            - Truncates long prompts in the simulated echo to keep output bounded.
        """
        await self._simulate_behavior("llm")
        preview = request.prompt.strip()[:80]
        return LLMResponse(
            text=f"[SIMULATED LLM RESPONSE] Guidance for: {preview}",
            metadata=self._metadata(),
        )

    async def stream_generate(self, request: LLMRequest) -> AsyncIterator[str]:
        """
        Input:
            request (LLMRequest):
                Typed LLM generation request.

        Processing:
            1. Run _simulate_behavior('llm') before yielding chunks.
            2. Split the deterministic simulated text into word chunks and yield each.

        Output:
            AsyncIterator[str]:
                Stream of simulated response tokens.

        Edge Cases Considered:
            - Raises configured simulated errors before yielding any chunk.
        """
        await self._simulate_behavior("llm")
        chunks = ["[SIMULATED", " LLM", " STREAM]", f" {request.prompt.strip()[:40]}"]
        for chunk in chunks:
            yield chunk


class MockSpeechToTextProvider(_BaseMockProvider):
    """Deterministic mock implementation of SpeechToTextProvider."""

    def __init__(
        self,
        model_name: str = "mock-stt-v1",
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated STT model identifier.
            simulated_delay_seconds (float):
                Optional delay before returning transcription.
            simulate_error (bool):
                Whether to raise ProviderError.
            simulate_timeout (bool):
                Whether to raise ProviderTimeoutError.

        Processing:
            1. Delegate initialization to _BaseMockProvider.

        Output:
            None: Initializes MockSpeechToTextProvider.

        Edge Cases Considered:
            - Uses 'mock-stt-v1' by default.
        """
        super().__init__(model_name, simulated_delay_seconds, simulate_error, simulate_timeout)

    async def transcribe(self, request: STTRequest) -> STTResponse:
        """
        Input:
            request (STTRequest):
                Typed speech-to-text request containing audio bytes and language hint.

        Processing:
            1. Run _simulate_behavior('stt').
            2. Return a deterministic simulated transcript noting byte length and language.

        Output:
            STTResponse:
                Simulated transcription result.

        Edge Cases Considered:
            - Preserves the requested language_code as detected_language.
        """
        await self._simulate_behavior("stt")
        return STTResponse(
            transcript=f"[SIMULATED TRANSCRIPT] ({len(request.audio_bytes)} bytes)",
            detected_language=request.language_code,
            metadata=self._metadata(),
        )

    async def stream_transcribe(self, request: STTRequest) -> AsyncIterator[str]:
        """
        Input:
            request (STTRequest):
                Typed speech-to-text request.

        Processing:
            1. Run _simulate_behavior('stt').
            2. Yield deterministic partial transcript segments.

        Output:
            AsyncIterator[str]:
                Stream of simulated partial transcript strings.

        Edge Cases Considered:
            - Propagates simulated errors before yielding.
        """
        await self._simulate_behavior("stt")
        for part in ("[SIMULATED PARTIAL]", f" lang={request.language_code}"):
            yield part


class MockTextToSpeechProvider(_BaseMockProvider):
    """Deterministic mock implementation of TextToSpeechProvider."""

    def __init__(
        self,
        model_name: str = "mock-tts-v1",
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated TTS model identifier.
            simulated_delay_seconds (float):
                Optional delay before returning audio.
            simulate_error (bool):
                Whether to raise ProviderError.
            simulate_timeout (bool):
                Whether to raise ProviderTimeoutError.

        Processing:
            1. Delegate initialization to _BaseMockProvider.

        Output:
            None: Initializes MockTextToSpeechProvider.

        Edge Cases Considered:
            - Uses 'mock-tts-v1' by default.
        """
        super().__init__(model_name, simulated_delay_seconds, simulate_error, simulate_timeout)

    async def synthesize(self, request: TTSRequest) -> TTSResponse:
        """
        Input:
            request (TTSRequest):
                Typed text-to-speech request containing text, language, and voice.

        Processing:
            1. Run _simulate_behavior('tts').
            2. Encode a deterministic placeholder byte payload representing simulated audio.

        Output:
            TTSResponse:
                Simulated audio bytes and metadata.

        Edge Cases Considered:
            - Produces non-empty deterministic bytes regardless of input language.
        """
        await self._simulate_behavior("tts")
        payload = f"SIMULATED_AUDIO:{request.language_code}:{request.text[:32]}".encode()
        return TTSResponse(
            audio_bytes=payload,
            audio_format="wav",
            metadata=self._metadata(),
        )

    async def stream_synthesize(self, request: TTSRequest) -> AsyncIterator[bytes]:
        """
        Input:
            request (TTSRequest):
                Typed text-to-speech request.

        Processing:
            1. Run _simulate_behavior('tts').
            2. Yield deterministic simulated audio byte chunks.

        Output:
            AsyncIterator[bytes]:
                Stream of simulated audio chunks.

        Edge Cases Considered:
            - Splits payload cleanly into two deterministic byte chunks.
        """
        await self._simulate_behavior("tts")
        yield b"SIMULATED_AUDIO_CHUNK_1:"
        yield request.language_code.encode("utf-8")


class MockOCRProvider(_BaseMockProvider):
    """Deterministic mock implementation of OCRProvider."""

    def __init__(
        self,
        model_name: str = "mock-ocr-v1",
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated OCR model identifier.
            simulated_delay_seconds (float):
                Optional delay before returning OCR text.
            simulate_error (bool):
                Whether to raise ProviderError.
            simulate_timeout (bool):
                Whether to raise ProviderTimeoutError.

        Processing:
            1. Delegate initialization to _BaseMockProvider.

        Output:
            None: Initializes MockOCRProvider.

        Edge Cases Considered:
            - Uses 'mock-ocr-v1' by default.
        """
        super().__init__(model_name, simulated_delay_seconds, simulate_error, simulate_timeout)

    async def extract_text(self, request: OCRRequest) -> OCRResponse:
        """
        Input:
            request (OCRRequest):
                Typed OCR request containing document bytes and MIME type.

        Processing:
            1. Run _simulate_behavior('ocr').
            2. Return deterministic simulated extracted text referencing MIME type and size.

        Output:
            OCRResponse:
                Simulated OCR extraction result.

        Edge Cases Considered:
            - Always reports page_count=1 for deterministic mock output.
        """
        await self._simulate_behavior("ocr")
        return OCRResponse(
            extracted_text=(
                f"[SIMULATED OCR] mime={request.mime_type} bytes={len(request.document_bytes)}"
            ),
            page_count=1,
            metadata=self._metadata(),
        )


class MockVisionProvider(_BaseMockProvider):
    """Deterministic mock implementation of VisionProvider."""

    def __init__(
        self,
        model_name: str = "mock-vision-v1",
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated vision model identifier.
            simulated_delay_seconds (float):
                Optional delay before returning analysis.
            simulate_error (bool):
                Whether to raise ProviderError.
            simulate_timeout (bool):
                Whether to raise ProviderTimeoutError.

        Processing:
            1. Delegate initialization to _BaseMockProvider.

        Output:
            None: Initializes MockVisionProvider.

        Edge Cases Considered:
            - Uses 'mock-vision-v1' by default.
        """
        super().__init__(model_name, simulated_delay_seconds, simulate_error, simulate_timeout)

    async def analyze_image(self, request: VisionRequest) -> VisionResponse:
        """
        Input:
            request (VisionRequest):
                Typed visual analysis request with image bytes and prompt.

        Processing:
            1. Run _simulate_behavior('vision').
            2. Return a deterministic simulated description referencing prompt and image size.

        Output:
            VisionResponse:
                Simulated visual analysis result.

        Edge Cases Considered:
            - Truncates long prompts to keep deterministic output concise.
        """
        await self._simulate_behavior("vision")
        return VisionResponse(
            description=(
                f"[SIMULATED VISION] image_bytes={len(request.image_bytes)} "
                f"prompt={request.prompt.strip()[:60]}"
            ),
            metadata=self._metadata(),
        )


class MockEmbeddingProvider(_BaseMockProvider):
    """Deterministic mock implementation of EmbeddingProvider."""

    def __init__(
        self,
        model_name: str = "mock-embedding-v1",
        dimensions: int = 8,
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated embedding model identifier.
            dimensions (int):
                Fixed vector dimensionality returned by the mock provider.
            simulated_delay_seconds (float):
                Optional delay before returning embeddings.
            simulate_error (bool):
                Whether to raise ProviderError.
            simulate_timeout (bool):
                Whether to raise ProviderTimeoutError.

        Processing:
            1. Delegate base initialization to _BaseMockProvider.
            2. Store vector dimensionality (clamped to at least 1).

        Output:
            None: Initializes MockEmbeddingProvider.

        Edge Cases Considered:
            - Clamps dimensions to >= 1 to guarantee valid EmbeddingResponse output.
        """
        super().__init__(model_name, simulated_delay_seconds, simulate_error, simulate_timeout)
        self._dimensions = max(1, dimensions)

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        """
        Input:
            request (EmbeddingRequest):
                Typed embedding request containing a list of input texts.

        Processing:
            1. Run _simulate_behavior('embedding').
            2. Deterministically compute a fixed-length float vector for each input text
               based on normalized character ordinals.
            3. Return EmbeddingResponse with matching dimensions and simulated metadata.

        Output:
            EmbeddingResponse:
                Deterministic embedding vectors for all input texts.

        Edge Cases Considered:
            - Handles empty individual strings inside `texts` without division by zero.
        """
        await self._simulate_behavior("embedding")
        vectors: list[list[float]] = []
        for text in request.texts:
            seed = sum(ord(ch) for ch in text) % 100
            vector = [round((seed + idx) / 100.0, 4) for idx in range(self._dimensions)]
            vectors.append(vector)

        return EmbeddingResponse(
            embeddings=vectors,
            dimensions=self._dimensions,
            metadata=self._metadata(),
        )


class MockTranslationProvider(_BaseMockProvider):
    """Deterministic mock implementation of TranslationProvider."""

    def __init__(
        self,
        model_name: str = "mock-translation-v1",
        simulated_delay_seconds: float = 0.0,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            model_name (str):
                Simulated translation model identifier.
            simulated_delay_seconds (float):
                Optional delay before returning translation.
            simulate_error (bool):
                Whether to raise ProviderError.
            simulate_timeout (bool):
                Whether to raise ProviderTimeoutError.

        Processing:
            1. Delegate initialization to _BaseMockProvider.

        Output:
            None: Initializes MockTranslationProvider.

        Edge Cases Considered:
            - Uses 'mock-translation-v1' by default.
        """
        super().__init__(model_name, simulated_delay_seconds, simulate_error, simulate_timeout)

    async def translate(self, request: TranslationRequest) -> TranslationResponse:
        """
        Input:
            request (TranslationRequest):
                Typed translation request with text, source_language, and target_language.

        Processing:
            1. Run _simulate_behavior('translation').
            2. Return a deterministic simulated translation string tagged with language pair.

        Output:
            TranslationResponse:
                Simulated translation output with metadata.

        Edge Cases Considered:
            - Preserves source text clearly marked as simulated rather than real translation.
        """
        await self._simulate_behavior("translation")
        return TranslationResponse(
            translated_text=(
                f"[SIMULATED TRANSLATION {request.source_language}->{request.target_language}] "
                f"{request.text.strip()}"
            ),
            metadata=self._metadata(),
        )
