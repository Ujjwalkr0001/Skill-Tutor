# HunarVerse Annotation Helper — Windows Installer & Release Guide

## Modes
- **Default Browser Mode (no installation):** Open `/checkpoint3`, share your screen, learn by voice, and see highlights over the shared-screen preview.
- **Enhanced Desktop Mode (optional Windows helper):** Installs `HunarVerse Annotation Helper` so the website stays your only visible tutor interface while Electron renders transparent, click-through highlights directly over Excel, PowerPoint, Canva, VS Code, and other desktop apps.
- **Standalone Electron Mode (preserved):** Launch the app directly without `--annotation-only` or run `npm start` from `desktop-companion/`.

## Custom Protocol (`hunarverse://`)
The installer registers the `hunarverse://` protocol:
- `hunarverse://launch?mode=annotation-only` starts the helper silently in `ANNOTATION_ONLY` mode (loopback bridge bound to `http://127.0.0.1:47831`, no tutor console, no mic, no OCR, no LLM/STT/TTS).
- Origin validation strictly allowlists `http://127.0.0.1:8000`, `http://localhost:8000`, and `https://skill-tutor.onrender.com`.
- Every pairing generates a session-bound `X-HV-Bridge-Token`.

## Building the Windows NSIS Installer
> **Requires no Node.js, Python, or terminal for end users.** Developers build once on Windows:
```powershell
cd desktop-companion
npm install
npm run dist:win
```
Output: `desktop-companion/dist/HunarVerse Annotation Helper Setup <version>.exe`

Generate a SHA-256 checksum before uploading to GitHub Releases:
```powershell
Get-FileHash "desktop-companion\dist\HunarVerse Annotation Helper Setup *.exe" -Algorithm SHA256
```
Upload the `.exe` and its SHA-256 checksum text to **GitHub Releases** (`https://github.com/Ujjwalkr0001/Skill-Tutor/releases`).
Electron binaries are **never** included inside the Render Docker image.

## Unsigned Windows Installer Limitation
The initial release is **not code-signed** (`signAndEditExecutable: false`). Windows SmartScreen may show *"Windows protected your PC"*:
1. Click **More info**.
2. Verify the file's SHA-256 matches the GitHub Release checksum.
3. Click **Run anyway** to install.

Code signing with an OV/EV certificate can be added later without changing the protocol or website flow.

## Production Rollback Procedure
- Render deployment branch: `main` (Docker runtime, free tier, `LOW_MEMORY_MODE=true`, `VECTOR_STORE_PROVIDER=pgvector`).
- Previous known-good commit: **`98f093b`**.
- To roll back: trigger a Render deploy of commit `98f093b` (or `git revert` the merge commit on `main` and push).
