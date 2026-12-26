"""Typed request/response models for AI provider interfaces."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProviderMetadata(BaseModel):
    """Metadata describing the provider execution and simulation status."""

    provider_name: str = Field(..., description="Identifier of the provider implementation.")
    model_name: str = Field(..., description="Model identifier used for the request.")
    is_simulated: bool = Field(
        default=False,
        description="True when output comes from a deterministic mock provider.",
    )


class LLMRequest(BaseModel):
    """Input payload for text generation."""

    prompt: str = Field(..., min_length=1, description="User or system prompt text.")
    system_instruction: str | None = Field(
        default=None,
        description="Optional system guidance for the model.",
    )
    max_tokens: int = Field(default=512, ge=1, le=8192, description="Maximum output tokens.")
    temperature: float = Field(default=0.2, ge=0.0, le=2.0, description="Sampling temperature.")


class LLMResponse(BaseModel):
    """Output payload from text generation."""

    text: str = Field(..., description="Generated text response.")
    metadata: ProviderMetadata = Field(..., description="Execution metadata.")


class STTRequest(BaseModel):
    """Input payload for speech-to-text transcription."""

    audio_bytes: bytes = Field(..., min_length=1, description="Raw or encoded audio bytes.")
    language_code: str = Field(default="hi-IN", description="BCP-47 language hint.")
    sample_rate_hz: int = Field(default=16000, ge=8000, le=48000, description="Audio sample rate.")


class STTResponse(BaseModel):
    """Output payload from speech-to-text transcription."""

    transcript: str = Field(..., description="Transcribed text.")
    detected_language: str = Field(..., description="Detected or applied language code.")
    metadata: ProviderMetadata = Field(..., description="Execution metadata.")


class TTSRequest(BaseModel):
    """Input payload for text-to-speech synthesis."""

    text: str = Field(..., min_length=1, description="Text to synthesize into speech.")
    language_code: str = Field(default="hi-IN", description="Target speech language code.")
    voice_id: str = Field(default="default", description="Voice persona identifier.")


class TTSResponse(BaseModel):
    """Output payload from text-to-speech synthesis."""

    audio_bytes: bytes = Field(..., description="Synthesized audio bytes.")
    audio_format: str = Field(default="wav", description="Audio container or codec format.")
    metadata: ProviderMetadata = Field(..., description="Execution metadata.")


class OCRRequest(BaseModel):
    """Input payload for document OCR and layout extraction."""

    document_bytes: bytes = Field(..., min_length=1, description="Image or PDF document bytes.")
    mime_type: str = Field(default="image/png", description="MIME type of the document.")
    language_hint: str = Field(default="hi-IN", description="Primary document language hint.")


class OCRResponse(BaseModel):
    """Output payload from document OCR."""

    extracted_text: str = Field(..., description="Extracted plain or markdown text.")
    page_count: int = Field(default=1, ge=1, description="Number of processed pages.")
    metadata: ProviderMetadata = Field(..., description="Execution metadata.")


class VisionRequest(BaseModel):
    """Input payload for visual scene or screen understanding."""

    image_bytes: bytes = Field(..., min_length=1, description="Encoded image frame bytes.")
    prompt: str = Field(..., min_length=1, description="Question or instruction about the image.")


class VisionResponse(BaseModel):
    """Output payload from visual understanding."""

    description: str = Field(..., description="Observed visual description or answer.")
    metadata: ProviderMetadata = Field(..., description="Execution metadata.")


class EmbeddingRequest(BaseModel):
    """Input payload for generating dense vector embeddings."""

    texts: list[str] = Field(..., min_length=1, description="Non-empty list of texts to embed.")


class EmbeddingResponse(BaseModel):
    """Output payload containing embedding vectors."""

    embeddings: list[list[float]] = Field(
        ...,
        description="List of dense float vectors corresponding 1:1 with input texts.",
    )
    dimensions: int = Field(..., ge=1, description="Dimensionality of each embedding vector.")
    metadata: ProviderMetadata = Field(..., description="Execution metadata.")


class TranslationRequest(BaseModel):
    """Input payload for text translation."""

    text: str = Field(..., min_length=1, description="Source text to translate.")
    source_language: str = Field(..., description="Source BCP-47 language code.")
    target_language: str = Field(..., description="Target BCP-47 language code.")


class TranslationResponse(BaseModel):
    """Output payload from text translation."""

    translated_text: str = Field(..., description="Translated text in target language.")
    metadata: ProviderMetadata = Field(..., description="Execution metadata.")
