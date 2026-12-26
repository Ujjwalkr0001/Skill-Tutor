# Module 3 — Resource Management, YouTube Acquisition & Multimodal Ingestion Foundation

## 1. Module Objective

Module 3 provides secure, persistent resource management, streaming file uploads, content hashing & deduplication, YouTube URL validation/normalization, policy-gated metadata/media/transcript acquisition, a PostgreSQL-backed background worker, versioning, soft deletion with cooperative cancellation, and a unified `VideoProcessingInput` manifest contract for Module 4.

No OCR, STT inference, frame extraction, embeddings, knowledge graph construction, or curriculum generation are performed in Module 3.

## 2. Database Schema (Alembic `0002_m03_resources`)

Five tables created on hosted Neon PostgreSQL:

1. **`resources`**: Logical resource identity (`resource_id`, `learner_id`, `goal_id`, `title`, `resource_type`, `original_filename`, `original_url`, `normalized_url`, `external_video_id`, `current_version_id`, `deleted_at`)
2. **`resource_versions`**: Version snapshots (`version_id`, `resource_id`, `version_number` UNIQUE per resource, `content_hash`, `storage_key`, `mime_type`, `size_bytes`, `acquisition_status`, `ingestion_status`, `processing_strategy`, `limitations`)
3. **`media_metadata`**: Technical metadata (`resource_version_id` PK/FK, `external_video_id`, `duration_seconds`, `width`, `height`, `fps`, `video_codec`, `audio_codec`, `has_audio`, `has_video`, `container_format`, `estimated_size_bytes`, `actual_size_bytes`, `source_language`, `available_caption_languages`, `metadata_source`)
4. **`resource_artifacts`**: Stored artifacts (`artifact_id`, `resource_version_id`, `artifact_type`, `storage_key`, `content_hash`, `mime_type`, `size_bytes`, `language`, `acquisition_method`, `source_reference`)
5. **`resource_jobs`**: Persistent PostgreSQL queue (`job_id`, `resource_id`, `resource_version_id`, `learner_id`, `job_type`, `status`, `attempts`, `max_retries`, `next_run_at`, `lease_expires_at`, `worker_id`, `cancel_requested`, `error_message`)

## 3. API Endpoints

- `POST /api/v1/learners/me/goals/{goal_id}/resources/files`
- `POST /api/v1/learners/me/goals/{goal_id}/resources/urls`
- `GET /api/v1/learners/me/goals/{goal_id}/resources`
- `GET /api/v1/resources/{resource_id}`
- `GET /api/v1/resources/{resource_id}/versions`
- `POST /api/v1/resources/{resource_id}/versions`
- `POST /api/v1/resources/{resource_id}/refresh`
- `GET /api/v1/resources/{resource_id}/status`
- `POST /api/v1/resources/{resource_id}/retry`
- `POST /api/v1/resources/{resource_id}/cancel`
- `DELETE /api/v1/resources/{resource_id}`

## 4. Real vs. Mock Provider Status

- **Real local tooling:**
  - Streaming file uploads, SHA-256 hashing, magic-byte signature validation, filename sanitization, and path-confined `LocalStorageProvider`.
  - FFprobe 7.1.1 local media metadata inspection (`media/media_inspector.py`).
  - WebVTT/SRT/JSON subtitle parsing and normalization (`acquisition/subtitle_parser.py`).
  - PostgreSQL-backed persistent job claiming (`SELECT ... FOR UPDATE SKIP LOCKED`), lease recovery, and cooperative cancellation.
- **Mock / Policy-gated adapters:**
  - `MockYouTubeMetadataProvider`, `MockMediaAcquisitionProvider`, and `MockTranscriptAcquisitionProvider` are deterministic offline mocks.
  - Live YouTube media downloading is **disabled by default** (`YOUTUBE_MEDIA_ACQUISITION_ENABLED=false`) and no unauthorized downloader is active.

## 5. Worker Startup Command (PowerShell)

```powershell
.\.venv\Scripts\python.exe -m backend.app.modules.m03_resources.workers.acquisition_worker
```

## 6. Workflow Diagrams

- Combined overview: [graph-3.png](../graphs/graph-3.png) ([graph-3.dot](../graphs/graph-3.dot))
- Individual workflows: `graph-3-a.png` (upload), `graph-3-b.png` (YouTube registration), `graph-3-c.png` (policy), `graph-3-d.png` (media & transcript), `graph-3-e.png` (worker lifecycle), `graph-3-f.png` (manifest), `graph-3-g.png` (versioning & deletion).

## 7. Security & Known Limitations

- Magic-byte inspection and FFprobe metadata checks are **not** comprehensive malware scanning or full media integrity verification.
- URL validation at registration prevents obvious SSRF targets (`localhost`, private/loopback/metadata IPs, non-HTTP schemes, embedded credentials); future live website fetchers must also enforce DNS-resolution and redirect validation.
- No live YouTube Data API or `yt-dlp` adapter is enabled in Module 3.
