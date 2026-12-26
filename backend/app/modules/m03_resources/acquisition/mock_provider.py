"""Deterministic mock providers for offline YouTube metadata, media, and transcripts."""

from __future__ import annotations

from pathlib import Path

from backend.app.core.exceptions import ProviderError, ProviderTimeoutError
from backend.app.modules.m03_resources.acquisition.interfaces import (
    MediaAcquisitionRequest,
    MediaAcquisitionResult,
    TranscriptAcquisitionRequest,
    TranscriptAcquisitionResult,
)
from backend.app.modules.m03_resources.acquisition.subtitle_parser import (
    parse_subtitle_file,
    select_caption_language,
)
from backend.app.modules.m03_resources.enums import AcquisitionStatus, CaptionSourceType
from backend.app.modules.m03_resources.schemas import RemoteVideoMetadata
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider


class MockYouTubeMetadataProvider:
    """Deterministic offline mock for YouTube metadata lookup."""

    def __init__(
        self,
        metadata_map: dict[str, RemoteVideoMetadata] | None = None,
        simulate_error: bool = False,
        simulate_timeout: bool = False,
    ) -> None:
        """
        Input:
            metadata_map (dict[str, RemoteVideoMetadata] | None):
                Optional mapping from `video_id` to canned RemoteVideoMetadata.
            simulate_error (bool):
                When True, raises ProviderError.
            simulate_timeout (bool):
                When True, raises ProviderTimeoutError.

        Processing:
            1. Store fixture mapping and failure simulation flags.

        Output:
            None: Initializes MockYouTubeMetadataProvider.

        Edge Cases Considered:
            - Defaults to predictable metadata when no fixture override exists.
        """
        self._metadata_map = metadata_map or {}
        self._simulate_error = simulate_error
        self._simulate_timeout = simulate_timeout

    async def fetch_video_metadata(self, video_id: str) -> RemoteVideoMetadata:
        """
        Input:
            video_id (str):
                YouTube video identifier to inspect.

        Processing:
            1. Raise simulated timeout/error if configured.
            2. Return canned metadata from `self._metadata_map` if present.
            3. Otherwise return a safe default mock metadata object with
               `is_authorized_for_download=False`.

        Output:
            RemoteVideoMetadata:
                Simulated remote video metadata clearly tagged `metadata_source='mock_metadata'`.

        Edge Cases Considered:
            - Does not perform any live network requests.
        """
        if self._simulate_timeout:
            raise ProviderTimeoutError(
                message="Simulated timeout fetching YouTube metadata.",
                details={"video_id": video_id},
            )
        if self._simulate_error:
            raise ProviderError(
                message="Simulated error fetching YouTube metadata.",
                details={"video_id": video_id},
            )

        if video_id in self._metadata_map:
            return self._metadata_map[video_id]

        return RemoteVideoMetadata(
            video_id=video_id,
            title=f"[SIMULATED] Tutorial Video {video_id}",
            duration_seconds=480.0,
            source_url=f"https://www.youtube.com/watch?v={video_id}",
            available_caption_languages=["hi-IN", "en-IN"],
            estimated_size_bytes=25 * 1024 * 1024,
            availability_status="available",
            metadata_source="mock_metadata",
            is_authorized_for_download=False,
        )


class MockMediaAcquisitionProvider:
    """Deterministic offline mock for authorized video media acquisition."""

    def __init__(
        self,
        storage: LocalStorageProvider,
        sample_media_bytes: bytes | None = None,
        sample_file_path: Path | None = None,
        simulate_failure: bool = False,
    ) -> None:
        """
        Input:
            storage (LocalStorageProvider):
                Local storage provider where temporary media is written.
            sample_media_bytes (bytes | None):
                Optional raw bytes representing a sample video payload.
            sample_file_path (Path | None):
                Optional local fixture video file to copy instead of bytes.
            simulate_failure (bool):
                When True, returns FAILED status cleanly.

        Processing:
            1. Store references to storage, sample payload/path, and failure flag.

        Output:
            None: Initializes MockMediaAcquisitionProvider.

        Edge Cases Considered:
            - Refuses acquisition when `request.is_authorized` is False.
        """
        self._storage = storage
        self._sample_bytes = sample_media_bytes or b"\x00\x00\x00\x18ftypmp42MOCK_VIDEO_BYTES"
        self._sample_path = sample_file_path
        self._simulate_failure = simulate_failure

    async def acquire_video(
        self,
        request: MediaAcquisitionRequest,
    ) -> MediaAcquisitionResult:
        """
        Input:
            request (MediaAcquisitionRequest):
                Acquisition request containing authorization flag, limits, and temp key.

        Processing:
            1. Reject unauthorized requests with UNAVAILABLE.
            2. Return FAILED if `simulate_failure` is True.
            3. Copy fixture file or write sample bytes into `request.temp_storage_key`.
            4. Enforce `request.max_size_bytes` and clean up temp file on overflow.

        Output:
            MediaAcquisitionResult:
                Acquisition outcome with temp key, size, and `acquisition_method='mock_media'`.

        Edge Cases Considered:
            - Never claims successful download when unauthorized.
        """
        if not request.is_authorized:
            return MediaAcquisitionResult(
                status=AcquisitionStatus.UNAVAILABLE,
                acquisition_method="mock_media",
                error_message="Media acquisition is not authorized.",
            )
        if self._simulate_failure:
            return MediaAcquisitionResult(
                status=AcquisitionStatus.FAILED,
                acquisition_method="mock_media",
                error_message="Simulated media acquisition failure.",
            )

        data = self._sample_path.read_bytes() if self._sample_path else self._sample_bytes
        if len(data) > request.max_size_bytes:
            return MediaAcquisitionResult(
                status=AcquisitionStatus.FAILED,
                acquisition_method="mock_media",
                error_message="Acquired media exceeds maximum allowed size.",
            )

        size_bytes, _ = self._storage.save_bytes(request.temp_storage_key, data)
        return MediaAcquisitionResult(
            status=AcquisitionStatus.COMPLETED,
            temp_storage_key=request.temp_storage_key,
            actual_size_bytes=size_bytes,
            mime_type="video/mp4",
            acquisition_method="mock_media",
            source_reference=request.source_url,
        )


class MockTranscriptAcquisitionProvider:
    """Deterministic offline mock for authorized caption/transcript acquisition."""

    def __init__(
        self,
        available_vtt: dict[str, str] | None = None,
        simulate_failure: bool = False,
    ) -> None:
        """
        Input:
            available_vtt (dict[str, str] | None):
                Optional mapping from language code to raw WebVTT content.
            simulate_failure (bool):
                When True, returns FAILED status cleanly.

        Processing:
            1. Store mock WebVTT tracks and failure flag.

        Output:
            None: Initializes MockTranscriptAcquisitionProvider.

        Edge Cases Considered:
            - Provides a realistic deterministic default WebVTT snippet when omitted.
        """
        self._available_vtt = available_vtt or {
            "en-IN": (
                "WEBVTT\n\n"
                "00:00:01.000 --> 00:00:04.000\n"
                "Select the empty cell below the expenses.\n\n"
                "00:00:04.000 --> 00:00:08.000\n"
                "Now enter the SUM formula.\n"
            )
        }
        self._simulate_failure = simulate_failure

    async def acquire_transcript(
        self,
        request: TranscriptAcquisitionRequest,
    ) -> TranscriptAcquisitionResult:
        """
        Input:
            request (TranscriptAcquisitionRequest):
                Transcript acquisition request with language preferences.

        Processing:
            1. Return FAILED if `simulate_failure` is True.
            2. Select best available caption language via `select_caption_language()`.
            3. Parse WebVTT into normalized TranscriptSegment list.

        Output:
            TranscriptAcquisitionResult:
                Simulated caption result marked `acquisition_method='mock_transcript'`.

        Edge Cases Considered:
            - Returns UNAVAILABLE cleanly when no caption tracks exist.
        """
        if self._simulate_failure:
            return TranscriptAcquisitionResult(
                status=AcquisitionStatus.FAILED,
                acquisition_method="mock_transcript",
                error_message="Simulated transcript acquisition failure.",
            )

        selected_lang = select_caption_language(
            list(self._available_vtt.keys()),
            request.preferred_languages,
        )
        if selected_lang is None:
            return TranscriptAcquisitionResult(
                status=AcquisitionStatus.UNAVAILABLE,
                acquisition_method="mock_transcript",
                error_message="No captions available for this video.",
            )

        raw_vtt = self._available_vtt[selected_lang]
        segments = parse_subtitle_file(
            raw_vtt,
            subtitle_format="vtt",
            language=selected_lang,
            source_type=CaptionSourceType.MANUAL_CAPTION,
        )
        return TranscriptAcquisitionResult(
            status=AcquisitionStatus.COMPLETED,
            language=selected_lang,
            source_type=CaptionSourceType.MANUAL_CAPTION,
            raw_format="vtt",
            raw_content=raw_vtt,
            segments=segments,
            acquisition_method="mock_transcript",
        )
