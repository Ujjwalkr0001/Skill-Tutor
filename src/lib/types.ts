export type Difficulty = "beginner" | "intermediate" | "advanced";

export type MessageRole = "user" | "assistant";

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  followUpQuestion?: string;
  createdAt: string;
}

export type QuizQuestionType = "mcq" | "short_answer";

export interface QuizQuestion {
  id: string;
  type: QuizQuestionType;
  concept: string;
  prompt: string;
  options?: string[];
  correctOptionIndex?: number;
  sampleAnswer?: string;
  hint: string;
  explanation: string;
}

export interface QuizAttempt {
  id: string;
  completedAt: string;
  difficulty: Difficulty;
  score: number;
  total: number;
  answers: Record<string, string | number>;
}

export interface StudySession {
  id: string;
  title: string;
  topic: string;
  notes: string;
  difficulty: Difficulty;
  messages: ChatMessage[];
  quizQuestions: QuizQuestion[];
  quizAttempts: QuizAttempt[];
  createdAt: string;
  updatedAt: string;
}

export interface TutorRequestBody {
  topic: string;
  notes?: string;
  difficulty?: Difficulty;
  messages: Pick<ChatMessage, "role" | "content">[];
}

export interface ConceptCoverage {
  term: string;
  covered: boolean;
}

export interface TutorResponseBody {
  reply: string;
  followUpQuestion: string;
  concepts: ConceptCoverage[];
  provider: "local-socratic";
}

export interface QuizRequestBody {
  topic: string;
  notes?: string;
  difficulty?: Difficulty;
  count?: number;
}

export interface QuizResponseBody {
  questions: QuizQuestion[];
  provider: "local-socratic";
}
