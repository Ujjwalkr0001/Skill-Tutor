"use client";

import { useState, useSyncExternalStore } from "react";
import {
  ClipboardCheck,
  Download,
  FileText,
  Menu,
  MessageSquare,
  RotateCcw,
} from "lucide-react";
import { downloadSessionMarkdown } from "@/lib/export";
import {
  createId,
  createSession,
  getServerSessionsSnapshot,
  loadSessions,
  subscribeSessions,
  updateStoredSessions,
} from "@/lib/storage";
import { getConceptCoverage } from "@/lib/tutor-engine";
import type {
  ChatMessage,
  Difficulty,
  QuizResponseBody,
  StudySession,
  TutorResponseBody,
} from "@/lib/types";
import { SessionSidebar } from "./SessionSidebar";
import { TutorChatPanel } from "./TutorChatPanel";
import { QuizPanel } from "./QuizPanel";

type Mode = "chat" | "quiz";

export function StudyTutorApp() {
  const sessions = useSyncExternalStore(
    subscribeSessions,
    loadSessions,
    getServerSessionsSnapshot
  );
  const [activeSessionId, setActiveSessionId] = useState(
    "sample-photosynthesis"
  );
  const [mode, setMode] = useState<Mode>("chat");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [notesOpen, setNotesOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [quizLoading, setQuizLoading] = useState(false);
  const [quizError, setQuizError] = useState<string | null>(null);

  const activeSession =
    sessions.find((s) => s.id === activeSessionId) ?? sessions[0];
  const activeConcepts = getConceptCoverage({
    topic: activeSession.topic,
    notes: activeSession.notes,
    messages: activeSession.messages,
  });

  const updateSession = (
    id: string,
    updater: (session: StudySession) => StudySession
  ) => {
    updateStoredSessions((prev) =>
      prev.map((s) =>
        s.id === id ? { ...updater(s), updatedAt: new Date().toISOString() } : s
      )
    );
  };

  const handleCreateSession = (input: {
    topic: string;
    notes: string;
    difficulty: Difficulty;
  }) => {
    const next = createSession(input);
    updateStoredSessions((prev) => [next, ...prev]);
    setActiveSessionId(next.id);
    setMode("chat");
    setDraft("");
    setChatError(null);
    setQuizError(null);
  };

  const handleDeleteSession = (id: string) => {
    const updated = updateStoredSessions((prev) => {
      if (prev.length <= 1) return prev;
      return prev.filter((s) => s.id !== id);
    });
    if (id === activeSessionId) {
      setActiveSessionId(updated[0].id);
    }
  };

  const handleSendMessage = async (content: string) => {
    if (!activeSession) return;
    const userMessage: ChatMessage = {
      id: createId("msg"),
      role: "user",
      content,
      createdAt: new Date().toISOString(),
    };

    const nextHistory = [...activeSession.messages, userMessage];
    setDraft("");
    setChatError(null);
    setChatLoading(true);

    updateSession(activeSession.id, (s) => ({
      ...s,
      messages: nextHistory,
    }));

    try {
      const response = await fetch("/api/tutor", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          topic: activeSession.topic,
          notes: activeSession.notes,
          difficulty: activeSession.difficulty,
          messages: nextHistory.map(({ role, content: c }) => ({
            role,
            content: c,
          })),
        }),
      });

      if (!response.ok) {
        throw new Error("Could not get a tutor response. Please try again.");
      }

      const data = (await response.json()) as TutorResponseBody;
      const tutorMessage: ChatMessage = {
        id: createId("msg"),
        role: "assistant",
        content: data.reply,
        followUpQuestion: data.followUpQuestion,
        createdAt: new Date().toISOString(),
      };

      updateSession(activeSession.id, (s) => ({
        ...s,
        messages: [...s.messages, tutorMessage],
      }));
    } catch (err) {
      setChatError(
        err instanceof Error ? err.message : "Something went wrong."
      );
    } finally {
      setChatLoading(false);
    }
  };

  const handleGenerateQuiz = async (count: number) => {
    if (!activeSession) return;
    setQuizError(null);
    setQuizLoading(true);

    try {
      const response = await fetch("/api/quiz", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          topic: activeSession.topic,
          notes: activeSession.notes,
          difficulty: activeSession.difficulty,
          count,
        }),
      });

      if (!response.ok) {
        throw new Error("Could not generate quiz questions right now.");
      }

      const data = (await response.json()) as QuizResponseBody;
      updateSession(activeSession.id, (s) => ({
        ...s,
        quizQuestions: data.questions,
      }));
    } catch (err) {
      setQuizError(
        err instanceof Error ? err.message : "Something went wrong."
      );
    } finally {
      setQuizLoading(false);
    }
  };

  const handleResetChat = () => {
    if (!activeSession) return;
    const now = new Date().toISOString();
    updateSession(activeSession.id, (s) => ({
      ...s,
      messages: [
        {
          id: createId("msg"),
          role: "assistant",
          content: `Fresh start on **${s.topic}**! Your saved notes and quiz history are still intact.`,
          followUpQuestion: `In your own words, what is the core idea of **${s.topic}**?`,
          createdAt: now,
        },
      ],
    }));
    setDraft("");
    setChatError(null);
    setMode("chat");
  };

  const handleAskTutorFromQuiz = (prompt: string) => {
    setMode("chat");
    setDraft(prompt);
  };

  return (
    <div className="flex h-dvh overflow-hidden bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <SessionSidebar
        sessions={sessions}
        activeSessionId={activeSession.id}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onSelectSession={(id) => {
          setActiveSessionId(id);
          setChatError(null);
          setQuizError(null);
        }}
        onCreateSession={handleCreateSession}
        onDeleteSession={handleDeleteSession}
      />

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6 dark:border-slate-800 dark:bg-slate-950">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden dark:text-slate-300 dark:hover:bg-slate-800"
              aria-label="Open study sessions"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <h2 className="truncate text-base font-semibold text-slate-900 dark:text-slate-100">
                {activeSession.topic}
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {activeSession.notes.trim()
                  ? "Grounded in your study notes"
                  : "Add notes anytime for tailored questions"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={activeSession.difficulty}
              onChange={(e) =>
                updateSession(activeSession.id, (s) => ({
                  ...s,
                  difficulty: e.target.value as Difficulty,
                }))
              }
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700 outline-none focus:border-indigo-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
              aria-label="Tutor difficulty"
            >
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </select>

            <button
              type="button"
              onClick={handleResetChat}
              disabled={chatLoading}
              title="Restart this chat (keeps notes and quiz history)"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Reset</span>
            </button>

            <button
              type="button"
              onClick={() =>
                downloadSessionMarkdown(activeSession, activeConcepts)
              }
              title="Export topic, chat, and quiz history as Markdown"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
            >
              <Download className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Export</span>
            </button>

            <button
              type="button"
              onClick={() => setNotesOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                notesOpen
                  ? "border-indigo-300 bg-indigo-50 text-indigo-700 dark:border-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
              }`}
            >
              <FileText className="h-3.5 w-3.5" />
              Notes
            </button>

            <div className="flex rounded-xl bg-slate-100 p-1 dark:bg-slate-900">
              <button
                type="button"
                onClick={() => setMode("chat")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1 text-xs font-semibold transition ${
                  mode === "chat"
                    ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-800 dark:text-indigo-300"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                }`}
              >
                <MessageSquare className="h-3.5 w-3.5" />
                Tutor Chat
              </button>
              <button
                type="button"
                onClick={() => setMode("quiz")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1 text-xs font-semibold transition ${
                  mode === "quiz"
                    ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-800 dark:text-indigo-300"
                    : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
                }`}
              >
                <ClipboardCheck className="h-3.5 w-3.5" />
                Quiz
              </button>
            </div>
          </div>
        </header>

        {notesOpen ? (
          <div className="border-b border-slate-200 bg-indigo-50/40 px-4 py-3 sm:px-6 dark:border-slate-800 dark:bg-indigo-950/20">
            <div className="mx-auto max-w-3xl space-y-2">
              <div className="flex items-center justify-between">
                <label
                  htmlFor="study-notes"
                  className="text-xs font-semibold text-slate-700 dark:text-slate-300"
                >
                  Study notes for {activeSession.topic}
                </label>
                <span className="text-[11px] text-slate-500">
                  Auto-saved locally
                </span>
              </div>
              <textarea
                id="study-notes"
                rows={4}
                value={activeSession.notes}
                onChange={(e) =>
                  updateSession(activeSession.id, (s) => ({
                    ...s,
                    notes: e.target.value,
                  }))
                }
                placeholder="Paste textbook paragraphs, bullet points, or lecture notes here. The tutor and quiz generator will use them to ask smarter questions."
                className="w-full resize-y rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs leading-relaxed text-slate-800 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
            </div>
          </div>
        ) : null}

        {mode === "chat" ? (
          <TutorChatPanel
            topic={activeSession.topic}
            messages={activeSession.messages}
            concepts={activeConcepts}
            loading={chatLoading}
            error={chatError}
            draft={draft}
            onDraftChange={setDraft}
            onSendMessage={handleSendMessage}
            onSwitchToQuiz={() => setMode("quiz")}
          />
        ) : (
          <QuizPanel
            key={activeSession.id}
            topic={activeSession.topic}
            questions={activeSession.quizQuestions}
            attempts={activeSession.quizAttempts}
            loading={quizLoading}
            error={quizError}
            onGenerateQuiz={handleGenerateQuiz}
            onRecordAttempt={({ score, total, answers }) =>
              updateSession(activeSession.id, (s) => ({
                ...s,
                quizAttempts: [
                  ...s.quizAttempts,
                  {
                    id: createId("attempt"),
                    completedAt: new Date().toISOString(),
                    difficulty: s.difficulty,
                    score,
                    total,
                    answers,
                  },
                ],
              }))
            }
            onAskTutor={handleAskTutorFromQuiz}
          />
        )}
      </main>
    </div>
  );
}
