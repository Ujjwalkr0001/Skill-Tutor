

### Module 28 — Adaptive Pedagogical Reasoning
- Single-call adaptive pedagogy prioritizes answering spontaneous questions directly using live screen evidence, detects stale cached instructions without hardcoding app names, and validates objective progression on real learner evidence.

## Local setup

Use Python 3.11. From the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

The web console is at `http://127.0.0.1:8000/checkpoint3`. Put real credentials in the ignored `.env` file, never in `.env.example`.

Node modules are needed only when developing the optional native `desktop-companion`: run `npm ci` inside that folder. Learners use the browser and install nothing.

## Render and remote devices

`render.yaml` deploys only the FastAPI service on Render Free. The Docker image includes Python dependencies and FFmpeg; Electron and its node modules are not installed on the server. In Render's initial Blueprint setup, supply the requested Sarvam, hosted Postgres, Neo4j, Tavily, and YouTube credentials. The Postgres database must support pgvector. Render generates the JWT secret. Open `https://<your-service>.onrender.com/checkpoint3` on the learner's device.

For screen learning, the learner opens the Render HTTPS URL in a supported browser and clicks **Start Screen Learning**. They choose a screen or window and grant microphone access in the browser permission prompts. The original floating tutor design then opens with its red voice orb, lesson instructions, and hands-free voice detection; learners can ask questions simply by speaking. On browsers supporting Document Picture-in-Picture, **Pop out** keeps the tutor visible while working in another app. The learner does not install this repository, Node.js, or Electron. Screen and microphone capture run in the learner's browser; selected frames and voice turns are sent to the hosted backend for OCR, tutoring, and persistence. Keep the browser tab open during the session. The browser must ask for screen-sharing and microphone permission and cannot silently select a screen. Document Picture-in-Picture availability varies by browser. The optional `desktop-companion` remains a developer/native-client workflow and is not needed for this browser flow.

After deployment, set the GitHub repository variable `RENDER_SERVICE_URL` to the Render service's HTTPS base URL (for example `https://hunarverse-api.onrender.com`, without `/health`). In GitHub, open **Settings → Secrets and variables → Actions → Variables → New repository variable**. The `.github/workflows/render-keepalive.yml` workflow then requests `/health` from a GitHub runner every 10 minutes; run it once from **Actions → Render keepalive → Run workflow** to check the URL. This workflow cannot read a local or Render `.env` file, so adding the URL there alone does not activate it. The scheduled job is skipped until the GitHub variable is set. GitHub can delay or miss scheduled runs, and Render can still restart a Free service, so this is not an uptime guarantee. A continuously awake Free service uses nearly all 750 monthly Free instance hours.

Render Free has 512 MB RAM, one worker here, a 15 minute idle spin down, and no persistent disk. The 512 MB limit is **runtime memory**, not package download size. A Windows smoke check of API import plus one RapidOCR call peaked near 292 MB working set, but that cannot establish the Linux Render peak under concurrent users or video processing. Run a deployed load test and inspect Render memory graphs before treating the free plan as sufficient. Local uploads, extracted video frames, and the preparation cache under `data/` are lost when Render restarts or spins down; use durable object storage for those features before relying on them for returning users. Session and curriculum paths also need a full restart and multi-user test against the configured hosted database. The current Checkpoint 3 API does not provide complete user authentication, so restrict access to trusted testers until that is implemented.
