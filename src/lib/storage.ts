import type { Difficulty, StudySession } from "./types";

const STORAGE_KEY = "sarvam-study-tutor.sessions.v1";

const DEFAULT_SAMPLE_SESSION: StudySession = {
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
      createdAt: "2026-01-01T00:00:00.000Z",
    },
  ],
  quizQuestions: [],
  quizAttempts: [],
  createdAt: "2026-01-01T00:00:00.000Z",
  updatedAt: "2026-01-01T00:00:00.000Z",
};

const SERVER_SNAPSHOT: StudySession[] = [DEFAULT_SAMPLE_SESSION];

let cachedSessions: StudySession[] | null = null;
const listeners = new Set<() => void>();

function emitChange() {
  for (const listener of listeners) {
    listener();
  }
}

export function createId(prefix = "id"): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
  }
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`;
}

export function createSampleSession(): StudySession {
  return DEFAULT_SAMPLE_SESSION;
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
    return SERVER_SNAPSHOT;
  }
  if (cachedSessions) {
    return cachedSessions;
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      cachedSessions = SERVER_SNAPSHOT;
      saveSessions(cachedSessions);
      return cachedSessions;
    }
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed) || parsed.length === 0) {
      cachedSessions = SERVER_SNAPSHOT;
      saveSessions(cachedSessions);
      return cachedSessions;
    }
    cachedSessions = parsed as StudySession[];
    return cachedSessions;
  } catch {
    cachedSessions = SERVER_SNAPSHOT;
    return cachedSessions;
  }
}

export function getServerSessionsSnapshot(): StudySession[] {
  return SERVER_SNAPSHOT;
}

export function subscribeSessions(listener: () => void): () => void {
  listeners.add(listener);
  if (typeof window !== "undefined") {
    const onStorage = (event: StorageEvent) => {
      if (event.key === STORAGE_KEY) {
        cachedSessions = null;
        listener();
      }
    };
    window.addEventListener("storage", onStorage);
    return () => {
      listeners.delete(listener);
      window.removeEventListener("storage", onStorage);
    };
  }
  return () => {
    listeners.delete(listener);
  };
}

export function saveSessions(sessions: StudySession[]): void {
  cachedSessions = sessions;
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(sessions));
    } catch {
      // Ignore storage quota or private-browsing errors for the MVP
    }
  }
  emitChange();
}

export function updateStoredSessions(
  updater: (prev: StudySession[]) => StudySession[]
): StudySession[] {
  const next = updater(loadSessions());
  saveSessions(next);
  return next;
}
