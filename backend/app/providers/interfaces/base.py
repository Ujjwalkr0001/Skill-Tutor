"""Protocol interfaces for all AI capabilities in HunarVerse AI."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from backend.app.providers.interfaces.models import (
    EmbeddingRequest,
    EmbeddingResponse,
    LLMRequest,
    LLMResponse,
    OCRRequest,
    OCRResponse,
    STTRequest,
    STTResponse,
    TranslationRequest,
    TranslationResponse,
    TTSRequest,
    TTSResponse,
    VisionRequest,
    VisionResponse,
)


@runtime_checkable
class LLMProvider(Protocol):
    """Interface for text generation and streaming LLM reasoning."""

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the implementing provider's identifier string.

        Output:
            str:
                Provider name identifier.

        Edge Cases Considered:
            - Protocol property implemented by concrete providers.
        """
        ...

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Input:
            request (LLMRequest):
                Typed LLM generation request.

        Processing:
            1. Perform text generation using the configured backend.

        Output:
            LLMResponse:
                Generated text and provider metadata.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on failure.
        """
        ...

    def stream_generate(self, request: LLMRequest) -> AsyncIterator[str]:
        """
        Input:
            request (LLMRequest):
                Typed LLM generation request.

        Processing:
            1. Stream generated text chunks asynchronously.

        Output:
            AsyncIterator[str]:
                Async iterator yielding response text chunks.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError if streaming fails.
        """
        ...


@runtime_checkable
class SpeechToTextProvider(Protocol):
    """Interface for batch and streaming speech-to-text transcription."""

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the implementing provider's identifier string.

        Output:
            str:
                Provider name identifier.

        Edge Cases Considered:
            - Protocol property implemented by concrete providers.
        """
        ...

    async def transcribe(self, request: STTRequest) -> STTResponse:
        """
        Input:
            request (STTRequest):
                Typed speech-to-text request containing audio bytes.

        Processing:
            1. Transcribe audio bytes into text.

        Output:
            STTResponse:
                Transcribed text, detected language, and metadata.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on failure.
        """
        ...

    def stream_transcribe(self, request: STTRequest) -> AsyncIterator[str]:
        """
        Input:
            request (STTRequest):
                Typed speech-to-text request.

        Processing:
            1. Stream partial transcription segments asynchronously.

        Output:
            AsyncIterator[str]:
                Async iterator yielding partial transcript strings.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError if streaming fails.
        """
        ...


@runtime_checkable
class TextToSpeechProvider(Protocol):
    """Interface for batch and streaming text-to-speech synthesis."""

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the implementing provider's identifier string.

        Output:
            str:
                Provider name identifier.

        Edge Cases Considered:
            - Protocol property implemented by concrete providers.
        """
        ...

    async def synthesize(self, request: TTSRequest) -> TTSResponse:
        """
        Input:
            request (TTSRequest):
                Typed text-to-speech synthesis request.

        Processing:
            1. Convert input text into synthesized audio bytes.

        Output:
            TTSResponse:
                Audio payload, format, and provider metadata.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on failure.
        """
        ...

    def stream_synthesize(self, request: TTSRequest) -> AsyncIterator[bytes]:
        """
        Input:
            request (TTSRequest):
                Typed text-to-speech synthesis request.

        Processing:
            1. Stream synthesized audio chunks asynchronously.

        Output:
            AsyncIterator[bytes]:
                Async iterator yielding audio byte chunks.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError if streaming fails.
        """
        ...


@runtime_checkable
class OCRProvider(Protocol):
    """Interface for document OCR and layout extraction."""

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the implementing provider's identifier string.

        Output:
            str:
                Provider name identifier.

        Edge Cases Considered:
            - Protocol property implemented by concrete providers.
        """
        ...

    async def extract_text(self, request: OCRRequest) -> OCRResponse:
        """
        Input:
            request (OCRRequest):
                Typed OCR request with document bytes and MIME type.

        Processing:
            1. Extract text content from the supplied document.

        Output:
            OCRResponse:
                Extracted text, page count, and provider metadata.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on extraction failure.
        """
        ...


@runtime_checkable
class VisionProvider(Protocol):
    """Interface for visual scene, camera, or screen-share understanding."""

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the implementing provider's identifier string.

        Output:
            str:
                Provider name identifier.

        Edge Cases Considered:
            - Protocol property implemented by concrete providers.
        """
        ...

    async def analyze_image(self, request: VisionRequest) -> VisionResponse:
        """
        Input:
            request (VisionRequest):
                Typed visual understanding request with image bytes and prompt.

        Processing:
            1. Analyze the visual input according to the prompt.

        Output:
            VisionResponse:
                Visual description and provider metadata.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on analysis failure.
        """
        ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Interface for dense text embedding generation."""

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the implementing provider's identifier string.

        Output:
            str:
                Provider name identifier.

        Edge Cases Considered:
            - Protocol property implemented by concrete providers.
        """
        ...

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        """
        Input:
            request (EmbeddingRequest):
                Typed embedding request containing texts to embed.

        Processing:
            1. Compute dense vector embeddings for each input text.

        Output:
            EmbeddingResponse:
                Embedding vectors, dimensionality, and provider metadata.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on failure.
        """
        ...


@runtime_checkable
class TranslationProvider(Protocol):
    """Interface for multilingual text translation."""

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the implementing provider's identifier string.

        Output:
            str:
                Provider name identifier.

        Edge Cases Considered:
            - Protocol property implemented by concrete providers.
        """
        ...

    async def translate(self, request: TranslationRequest) -> TranslationResponse:
        """
        Input:
            request (TranslationRequest):
                Typed translation request with source/target languages and text.

        Processing:
            1. Translate the text from source_language to target_language.

        Output:
            TranslationResponse:
                Translated text and provider metadata.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on translation failure.
        """
        ...
