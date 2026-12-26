# SarvamHackathon — StudyTutor

An interactive **Socratic Study Tutor** web app built with Next.js (App Router, TypeScript, Tailwind CSS). It helps students understand topics more deeply by guiding them with follow-up questions and generating active-recall quizzes from their topic and notes.

## What's Included

- **Socratic Tutor Chat** (`POST /api/tutor`): Guides students with probing questions, hints when they get stuck, and feedback grounded in their pasted study notes.
- **Concept Coverage Tracker**: Tracks key concepts from your topic/notes as you explain them in chat, with clickable chips to jump straight into any uncovered concept.
- **Active Recall Quiz Generator** (`POST /api/quiz`): Generates a mix of multiple-choice (fill-in-the-blank from notes) and short-answer questions with optional hints, explanations, and instant scoring.
- **Ask Tutor from Quiz**: Jump from any quiz question directly into Tutor Chat with the question pre-filled.
- **Markdown Export**: Download any session's notes, key concept checklist, tutor conversation, and quiz attempts as a `.md` file.
- **Session Management**: Create, search, switch, delete, and reset chats cleanly, all persisted in browser `localStorage`.
- **Starter Sample Topic**: Comes pre-loaded with a *Photosynthesis* session so you can test the flow immediately.

## Tech Stack

- **Framework**: Next.js (App Router) + React + TypeScript
- **Styling**: Tailwind CSS
- **Icons**: `lucide-react`
- **Persistence**: Browser `localStorage` (in-memory/client-side MVP)

## Getting Started

```bash
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

## Project Structure

```text
src/
├── app/
│   ├── api/
│   │   ├── quiz/route.ts      # POST /api/quiz — generate quiz questions
│   │   └── tutor/route.ts     # POST /api/tutor — generate Socratic replies
│   ├── globals.css
│   ├── layout.tsx
│   └── page.tsx
├── components/
│   ├── ConceptTracker.tsx     # Key concept coverage bar & clickable chips
│   ├── QuizPanel.tsx          # Active recall quiz UI & attempt scoring
│   ├── RichText.tsx           # Safe **bold**/*italic* text renderer
│   ├── SessionSidebar.tsx     # Topic search, switcher & new session form
│   ├── StudyTutorApp.tsx      # Main client app, reset/export & localStorage sync
│   └── TutorChatPanel.tsx     # Socratic chat stream & prompt composer
└── lib/
    ├── export.ts              # Markdown study session formatter & downloader
    ├── storage.ts             # localStorage helpers & sample session
    ├── tutor-engine.ts        # Deterministic Socratic, concept & quiz engine (LLM-ready)
    └── types.ts               # Shared TypeScript interfaces
```

## Connecting a Real LLM (Next Step)

The tutor and quiz endpoints currently run on a deterministic local engine in `src/lib/tutor-engine.ts` so everything works out of the box with zero API keys. To wire up Sarvam AI (or another LLM provider), copy `.env.example` to `.env.local`, add your API key, and replace `generateTutorReply` and `generateQuizQuestions` in `src/lib/tutor-engine.ts` with server-side API calls.

## Scripts

- `npm run dev` — Start development server
- `npm run build` — Build for production
- `npm run start` — Run production build
- `npm run lint` — Run ESLint
