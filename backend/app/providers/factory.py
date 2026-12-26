"""Provider factory and registry for selecting configured AI providers."""

from __future__ import annotations

from dataclasses import dataclass

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConfigurationError
from backend.app.providers.interfaces.base import (
    EmbeddingProvider,
    LLMProvider,
    OCRProvider,
    SpeechToTextProvider,
    TextToSpeechProvider,
    TranslationProvider,
    VisionProvider,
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


@dataclass(frozen=True)
class ProviderRegistry:
    """Immutable container holding initialized AI provider instances."""

    provider_mode: str
    llm: LLMProvider
    stt: SpeechToTextProvider
    tts: TextToSpeechProvider
    ocr: OCRProvider
    vision: VisionProvider
    embedding: EmbeddingProvider
    translation: TranslationProvider


def _resolve_effective_provider(settings: AppSettings) -> str:
    """
    Input:
        settings (AppSettings):
            Validated application configuration.

    Processing:
        1. If `settings.mock_mode` is True, return 'mock'.
        2. Otherwise return `settings.ai_provider`.

    Output:
        str:
            Effective provider backend identifier ('mock', 'sarvam', or 'local').

    Edge Cases Considered:
        - Ensures mock_mode=True deterministically selects mock providers.
    """
    if settings.mock_mode:
        return "mock"
    return settings.ai_provider


def _reject_unimplemented_provider(provider_name: str, capability: str) -> None:
    """
    Input:
        provider_name (str):
            Configured provider identifier that is not yet implemented or unsupported.
        capability (str):
            AI capability requested (e.g., 'llm', 'stt').

    Processing:
        1. Raise ConfigurationError with a clear message explaining that no silent
           fallback is performed.

    Output:
        None: Always raises ConfigurationError.

    Edge Cases Considered:
        - Prevents silent fallback to mock or another provider when a real provider is chosen.
    """
    raise ConfigurationError(
        message=(
            f"Provider '{provider_name}' is not supported or not yet implemented "
            f"for capability '{capability}' in Module 1."
        ),
        details={"provider": provider_name, "capability": capability},
    )


def create_llm_provider(settings: AppSettings) -> LLMProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Determine the effective provider via _resolve_effective_provider(settings).
        2. Return MockLLMProvider when effective provider is 'mock'.
        3. Otherwise raise ConfigurationError via _reject_unimplemented_provider().

    Output:
        LLMProvider:
            Initialized LLMProvider implementation.

    Edge Cases Considered:
        - Rejects 'sarvam', 'local', or unknown providers explicitly without fallback.
    """
    effective = _resolve_effective_provider(settings)
    if effective == "mock":
        return MockLLMProvider()
    _reject_unimplemented_provider(effective, "llm")
    raise AssertionError("Unreachable")


def create_stt_provider(settings: AppSettings) -> SpeechToTextProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Determine the effective provider via _resolve_effective_provider(settings).
        2. Return MockSpeechToTextProvider when effective provider is 'mock'.
        3. Otherwise raise ConfigurationError.

    Output:
        SpeechToTextProvider:
            Initialized SpeechToTextProvider implementation.

    Edge Cases Considered:
        - Rejects unimplemented or unsupported providers without silent fallback.
    """
    effective = _resolve_effective_provider(settings)
    if effective == "mock":
        return MockSpeechToTextProvider()
    _reject_unimplemented_provider(effective, "stt")
    raise AssertionError("Unreachable")


def create_tts_provider(settings: AppSettings) -> TextToSpeechProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Determine the effective provider via _resolve_effective_provider(settings).
        2. Return MockTextToSpeechProvider when effective provider is 'mock'.
        3. Otherwise raise ConfigurationError.

    Output:
        TextToSpeechProvider:
            Initialized TextToSpeechProvider implementation.

    Edge Cases Considered:
        - Rejects unimplemented or unsupported providers without silent fallback.
    """
    effective = _resolve_effective_provider(settings)
    if effective == "mock":
        return MockTextToSpeechProvider()
    _reject_unimplemented_provider(effective, "tts")
    raise AssertionError("Unreachable")


def create_ocr_provider(settings: AppSettings) -> OCRProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Determine the effective provider via _resolve_effective_provider(settings).
        2. Return MockOCRProvider when effective provider is 'mock'.
        3. Otherwise raise ConfigurationError.

    Output:
        OCRProvider:
            Initialized OCRProvider implementation.

    Edge Cases Considered:
        - Rejects unimplemented or unsupported providers without silent fallback.
    """
    effective = _resolve_effective_provider(settings)
    if effective == "mock":
        return MockOCRProvider()
    _reject_unimplemented_provider(effective, "ocr")
    raise AssertionError("Unreachable")


def create_vision_provider(settings: AppSettings) -> VisionProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Determine the effective provider via _resolve_effective_provider(settings).
        2. Return MockVisionProvider when effective provider is 'mock'.
        3. Otherwise raise ConfigurationError.

    Output:
        VisionProvider:
            Initialized VisionProvider implementation.

    Edge Cases Considered:
        - Rejects unimplemented or unsupported providers without silent fallback.
    """
    effective = _resolve_effective_provider(settings)
    if effective == "mock":
        return MockVisionProvider()
    _reject_unimplemented_provider(effective, "vision")
    raise AssertionError("Unreachable")


def create_embedding_provider(settings: AppSettings) -> EmbeddingProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Determine the effective provider via _resolve_effective_provider(settings).
        2. Return MockEmbeddingProvider when effective provider is 'mock'.
        3. Otherwise raise ConfigurationError.

    Output:
        EmbeddingProvider:
            Initialized EmbeddingProvider implementation.

    Edge Cases Considered:
        - Rejects unimplemented or unsupported providers without silent fallback.
    """
    effective = _resolve_effective_provider(settings)
    if effective == "mock":
        return MockEmbeddingProvider()
    _reject_unimplemented_provider(effective, "embedding")
    raise AssertionError("Unreachable")


def create_translation_provider(settings: AppSettings) -> TranslationProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Determine the effective provider via _resolve_effective_provider(settings).
        2. Return MockTranslationProvider when effective provider is 'mock'.
        3. Otherwise raise ConfigurationError.

    Output:
        TranslationProvider:
            Initialized TranslationProvider implementation.

    Edge Cases Considered:
        - Rejects unimplemented or unsupported providers without silent fallback.
    """
    effective = _resolve_effective_provider(settings)
    if effective == "mock":
        return MockTranslationProvider()
    _reject_unimplemented_provider(effective, "translation")
    raise AssertionError("Unreachable")


def initialize_providers(settings: AppSettings) -> ProviderRegistry:
    """
    Input:
        settings (AppSettings):
            Validated application settings used to construct all AI providers.

    Processing:
        1. Resolve the effective provider mode.
        2. Construct each required provider capability using its factory function.
        3. Bundle all providers into an immutable ProviderRegistry.

    Output:
        ProviderRegistry:
            Registry containing all initialized AI provider instances.

    Edge Cases Considered:
        - Fails fast with ConfigurationError if any capability cannot be initialized.
    """
    effective = _resolve_effective_provider(settings)
    return ProviderRegistry(
        provider_mode=effective,
        llm=create_llm_provider(settings),
        stt=create_stt_provider(settings),
        tts=create_tts_provider(settings),
        ocr=create_ocr_provider(settings),
        vision=create_vision_provider(settings),
        embedding=create_embedding_provider(settings),
        translation=create_translation_provider(settings),
    )
