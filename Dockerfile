FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=1 \
    OMP_WAIT_POLICY=PASSIVE \
    OPENBLAS_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    VECLIB_MAXIMUM_THREADS=1 \
    ONNXRUNTIME_DISABLE_MEM_ARENA=1 \
    MALLOC_ARENA_MAX=2 \
    MALLOC_TRIM_THRESHOLD_=65536 \
    LOW_MEMORY_MODE=true

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install third-party dependencies in a cached layer invalidated only when pyproject.toml changes.
COPY pyproject.toml README.md ./
RUN python -c "import tomllib, subprocess, sys; deps = tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']; subprocess.check_call([sys.executable,'-m','pip','install','setuptools>=68.0','wheel',*deps])"

# Copy application source and runtime assets last so code edits reuse the cached dependency layer.
COPY . .
RUN pip install --no-deps --no-build-isolation -e .

CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --timeout-keep-alive 15 --limit-concurrency 20"]
