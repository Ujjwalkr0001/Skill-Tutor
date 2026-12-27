"""Runtime configuration for Module 7.9 adaptive perception and incremental OCR."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PerceptionConfig(BaseModel):
    """Tunable thresholds and budgets for Module 7.9 perception optimization."""

    ocr_provider: str = "rapidocr"
    det_limit_side_len: int = Field(default=480, ge=160, le=1920)
    use_angle_cls: bool = False
    intra_op_num_threads: int = Field(default=4, ge=1, le=32)

    # Change detection & incremental OCR thresholds
    diff_pixel_threshold: int = Field(default=18, ge=1, le=255)
    min_region_area_px: int = Field(default=220, ge=16)
    max_cursor_area_px: int = Field(default=480, ge=0)
    region_merge_gap_px: int = Field(default=24, ge=0, le=200)
    region_padding_px: int = Field(default=12, ge=0, le=100)
    full_refresh_area_ratio: float = Field(default=0.45, ge=0.1, le=1.0)
    scroll_shift_ratio_threshold: float = Field(default=0.35, ge=0.1, le=1.0)

    # Cache & freshness policies
    cache_max_regions_per_session: int = Field(default=128, ge=8, le=2048)
    cache_ttl_seconds: float = Field(default=15.0, ge=0.5, le=300.0)
    periodic_full_refresh_seconds: float = Field(default=25.0, ge=2.0, le=300.0)
    observation_fresh_window_ms: float = Field(default=4500.0, ge=200.0, le=60000.0)

    # Camera quality & stability thresholds
    min_sharpness_laplacian: float = Field(default=35.0, ge=0.0)
    max_camera_motion_mad: float = Field(default=26.0, ge=1.0, le=255.0)
    camera_periodic_detect_seconds: float = Field(default=2.5, ge=0.2, le=60.0)

    # Adaptive frame sampling & backpressure
    fast_loop_target_fps: float = Field(default=10.0, ge=1.0, le=30.0)
    max_pending_frames: int = Field(default=2, ge=1, le=32)
    max_pending_ocr_jobs: int = Field(default=1, ge=1, le=16)
    default_latency_budget_ms: float = Field(default=500.0, ge=50.0, le=30000.0)
