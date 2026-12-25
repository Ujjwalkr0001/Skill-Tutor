import type { Difficulty, StudySession } from "./types";

const STORAGE_KEY = "sarvam-study-tutor.sessions.v1";

export function createId(prefix = "id"): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
  }
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`;
}

export function createSampleSession(): StudySession {
  const now = new Date().toISOString();
  return {
    id: "sample-photosynthesis",
    title: "Photosynthesis",
    topic: "Photosynthesis",
    difficulty: "beginner",
    notes:
      "Photosynthesis is the process by which green plants convert sunlight, water, and carbon dioxide into glucose and oxygen. Chlorophyll inside chloroplasts absorbs light energy to drive these reactions. The light-dependent reactions occur in the thylakoid membranes and produce ATP and NADPH. The Calvin cycle happens in the stroma and uses ATP and NADPH to fix carbon dioxide into glucose.",
    messages: [
      {
        id: "msg-welcome",
        role: "assistant",
        content:
          "Welcome! I loaded a starter topic (**Photosynthesis**) so you can try the Socratic tutor right away. You can edit the notes or create a brand-new topic anytime.",
        followUpQuestion:
          "In your own words, what are the main ingredients plants need for photosynthesis, and what do they produce?",
        createdAt: now,
      },
    ],
    quizQuestions: [],
    quizAttempts: [],
    createdAt: now,
    updatedAt: now,
  };
}

export function createSession(input: {
  topic: string;
  notes?: string;
  difficulty?: Difficulty;
}): StudySession {
  const now = new Date().toISOString();
  const topic = input.topic.trim() || "Untitled Topic";
  return {
    id: createId("session"),
    title: topic,
    topic,
    notes: (input.notes ?? "").trim(),
    difficulty: input.difficulty ?? "beginner",
    messages: [
      {
        id: createId("msg"),
        role: "assistant",
        content: `Let's study **${topic}** together! I'll help you understand it deeply by asking guiding questions rather than just handing you answers.`,
        followUpQuestion: `To start, what do you already know about **${topic}**, or which part feels most confusing?`,
        createdAt: now,
      },
    ],
    quizQuestions: [],
    quizAttempts: [],
    createdAt: now,
    updatedAt: now,
  };
}

export function loadSessions(): StudySession[] {
  if (typeof window === "undefined") {
    return [createSampleSession()];
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      const initial = [createSampleSession()];
      saveSessions(initial);
      return initial;
    }
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed) || parsed.length === 0) {
      const initial = [createSampleSession()];
      saveSessions(initial);
      return initial;
    }
    return parsed as StudySession[];
  } catch {
    return [createSampleSession()];
  }
}

export function saveSessions(sessions: StudySession[]): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(sessions));
  } catch {
    // Ignore storage quota or private-browsing errors for the MVP
  }
}
