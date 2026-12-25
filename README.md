# SarvamHackathon — StudyTutor

An interactive **Socratic Study Tutor** web app built with Next.js (App Router, TypeScript, Tailwind CSS). It helps students understand topics more deeply by guiding them with follow-up questions and generating active-recall quizzes from their topic and notes.

## What's Included

- **Socratic Tutor Chat** (`POST /api/tutor`): Guides students with probing questions, hints when they get stuck, and feedback grounded in their pasted study notes.
- **Active Recall Quiz Generator** (`POST /api/quiz`): Generates a mix of multiple-choice (fill-in-the-blank from notes) and short-answer questions with optional hints, explanations, and instant scoring.
- **Ask Tutor from Quiz**: Jump from any quiz question directly into Tutor Chat with the question pre-filled.
- **Local Session Persistence**: Study sessions, chat history, notes, and quiz attempts are saved in browser `localStorage` for a fast hackathon MVP setup.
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
│   ├── QuizPanel.tsx          # Active recall quiz UI & attempt scoring
│   ├── RichText.tsx           # Safe **bold**/*italic* text renderer
│   ├── SessionSidebar.tsx     # Topic switcher & new session form
│   ├── StudyTutorApp.tsx      # Main client app & localStorage sync
│   └── TutorChatPanel.tsx     # Socratic chat stream & prompt composer
└── lib/
    ├── storage.ts             # localStorage helpers & sample session
    ├── tutor-engine.ts        # Deterministic Socratic & quiz engine (LLM-ready)
    └── types.ts               # Shared TypeScript interfaces
```

## Connecting a Real LLM (Next Step)

The tutor and quiz endpoints currently run on a deterministic local engine in `src/lib/tutor-engine.ts` so everything works out of the box with zero API keys. To wire up Sarvam AI (or another LLM provider), replace `generateTutorReply` and `generateQuizQuestions` in `src/lib/tutor-engine.ts` with server-side API calls using environment variables stored in `.env.local`.

## Scripts

- `npm run dev` — Start development server
- `npm run build` — Build for production
- `npm run start` — Run production build
- `npm run lint` — Run ESLint
