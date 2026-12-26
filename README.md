# HunarVerse AI

HunarVerse AI is a source-grounded, multilingual, multimodal, personalized AI learning and apprenticeship platform designed to empower women from Tier 2 and Tier 3 Indian cities to acquire digital, technical, and vocational skills in their native languages.

## Current Status

**Active Module:** Module 1 — Project Foundation & Infrastructure  
See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for the full 16-module roadmap and completion status, and [BLUEPRINT.md](BLUEPRINT.md) for the system architecture.

## Quick Start (Windows PowerShell)

```powershell
# 1. Create and activate virtual environment (if not already created)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install Module 1 dependencies
python -m pip install -e ".[dev]"

# 3. Copy environment template
Copy-Item .env.example .env

# 4. Run tests
python -m pytest tests/unit/test_module_01.py -v
python -m pytest tests/contracts/test_docstrings.py -v

# 5. Start the API server (mock mode)
python -m uvicorn backend.app.main:app --reload
```

## Documentation

- [System Blueprint](BLUEPRINT.md)
- [Implementation Status](IMPLEMENTATION_STATUS.md)
- [AI Provider Capability Matrix](docs/provider_matrix.md)
- [Module 1 Documentation](docs/modules/module-1.md)
