

### Module 28 — Adaptive Pedagogical Reasoning
- Single-call adaptive pedagogy prioritizes answering spontaneous questions directly using live screen evidence, detects stale cached instructions without hardcoding app names, and validates objective progression on real learner evidence.

## Local setup

Use Python 3.11 and Node.js 22. From the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Set-Location desktop-companion
npm ci
Set-Location ..
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

The web console is at `http://127.0.0.1:8000/checkpoint3`. Put real credentials in the ignored `.env` file, never in `.env.example`.

## Render and remote devices

`render.yaml` deploys only the FastAPI service on Render Free. The Docker image includes Python dependencies and FFmpeg; Electron and its node modules are not installed on the server. In Render's initial Blueprint setup, supply the requested Sarvam, hosted Postgres, Neo4j, Tavily, and YouTube credentials. The Postgres database must support pgvector. Render generates the JWT secret. Open `https://<your-service>.onrender.com/checkpoint3` on the learner's device.

For screen learning, the learner must also have this project's `desktop-companion` folder, Node.js, and Electron installed on their own Windows computer. Run `npm ci` there once. After starting a lesson in the browser, run the PowerShell command displayed by the page **on that learner's computer**, within 15 minutes. The command points the desktop client at the Render HTTPS URL and binds the exact session. Screen capture, microphone input, and the annotation overlay run on the learner's device; OCR, tutoring, persistence, and API calls run on the hosted backend. The server's old `/api/v1/cp3/launch-electron` route returns 409 because a web server cannot launch a desktop app on a remote computer. Camera and voice learning use the browser on the remote device.

Render Free has 512 MB RAM, one worker here, a 15 minute idle spin down, and no persistent disk. The 512 MB limit is **runtime memory**, not package download size. A Windows smoke check of API import plus one RapidOCR call peaked near 292 MB working set, but that cannot establish the Linux Render peak under concurrent users or video processing. Run a deployed load test and inspect Render memory graphs before treating the free plan as sufficient. Local uploads, extracted video frames, and the preparation cache under `data/` are lost when Render restarts or spins down; use durable object storage for those features before relying on them for returning users. Session and curriculum paths also need a full restart and multi-user test against the configured hosted database. The current Checkpoint 3 API does not provide complete user authentication, so restrict access to trusted testers until that is implemented.
