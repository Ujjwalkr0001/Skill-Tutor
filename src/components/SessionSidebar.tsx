"use client";

import { useState } from "react";
import {
  BookOpen,
  MessageSquare,
  Plus,
  Search,
  Trash2,
  X,
  CheckCircle2,
} from "lucide-react";
import type { Difficulty, StudySession } from "@/lib/types";

interface SessionSidebarProps {
  sessions: StudySession[];
  activeSessionId: string;
  open: boolean;
  onClose: () => void;
  onSelectSession: (id: string) => void;
  onCreateSession: (input: {
    topic: string;
    notes: string;
    difficulty: Difficulty;
  }) => void;
  onDeleteSession: (id: string) => void;
}

export function SessionSidebar({
  sessions,
  activeSessionId,
  open,
  onClose,
  onSelectSession,
  onCreateSession,
  onDeleteSession,
}: SessionSidebarProps) {
  const [creating, setCreating] = useState(false);
  const [topic, setTopic] = useState("");
  const [notes, setNotes] = useState("");
  const [difficulty, setDifficulty] = useState<Difficulty>("beginner");
  const [query, setQuery] = useState("");

  const normalizedQuery = query.trim().toLowerCase();
  const filteredSessions = normalizedQuery
    ? sessions.filter(
        (s) =>
          s.topic.toLowerCase().includes(normalizedQuery) ||
          s.notes.toLowerCase().includes(normalizedQuery)
      )
    : sessions;

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!topic.trim()) return;
    onCreateSession({ topic: topic.trim(), notes: notes.trim(), difficulty });
    setTopic("");
    setNotes("");
    setDifficulty("beginner");
    setCreating(false);
    onClose();
  };

  return (
    <>
      {open ? (
        <div
          className="fixed inset-0 z-30 bg-slate-900/30 backdrop-blur-[1px] lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      ) : null}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-slate-200 bg-white transition-transform duration-200 lg:static lg:translate-x-0 dark:border-slate-800 dark:bg-slate-950 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-4 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <BookOpen className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                StudyTutor
              </h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Socratic learning MVP
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800"
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-3">
          {!creating ? (
            <button
              type="button"
              onClick={() => setCreating(true)}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-3 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-700"
            >
              <Plus className="h-4 w-4" />
              New Study Topic
            </button>
          ) : (
            <form
              onSubmit={handleCreate}
              className="space-y-2.5 rounded-xl border border-indigo-200 bg-indigo-50/50 p-3 dark:border-indigo-900 dark:bg-indigo-950/30"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-indigo-900 dark:text-indigo-200">
                  Start a new topic
                </span>
                <button
                  type="button"
                  onClick={() => setCreating(false)}
                  className="rounded p-0.5 text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                  aria-label="Cancel new topic"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              <input
                type="text"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="e.g. Binary Search, World War II..."
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                autoFocus
                required
              />
              <select
                value={difficulty}
                onChange={(e) => setDifficulty(e.target.value as Difficulty)}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 outline-none focus:border-indigo-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
              >
                <option value="beginner">Beginner level</option>
                <option value="intermediate">Intermediate level</option>
                <option value="advanced">Advanced level</option>
              </select>
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Optional: paste notes or textbook snippet..."
                rows={3}
                className="w-full resize-none rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
              <button
                type="submit"
                className="w-full rounded-lg bg-indigo-600 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
              >
                Create Session
              </button>
            </form>
          )}
        </div>

        <div className="flex-1 overflow-y-auto px-3 pb-4">
          {sessions.length > 1 ? (
            <div className="relative mb-3">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search topics or notes..."
                aria-label="Search study sessions"
                className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pr-2.5 pl-8 text-xs text-slate-900 outline-none focus:border-indigo-500 focus:bg-white focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
            </div>
          ) : null}

          <p className="mb-2 px-1 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
            Study Sessions ({filteredSessions.length}
            {normalizedQuery ? ` of ${sessions.length}` : ""})
          </p>
          {filteredSessions.length === 0 ? (
            <p className="px-2 py-4 text-center text-xs text-slate-400">
              No topics match &ldquo;{query.trim()}&rdquo;.
            </p>
          ) : null}
          <ul className="space-y-1">
            {filteredSessions.map((session) => {
              const active = session.id === activeSessionId;
              const latestAttempt =
                session.quizAttempts[session.quizAttempts.length - 1];
              return (
                <li key={session.id}>
                  <div
                    className={`group flex items-start justify-between gap-2 rounded-xl px-3 py-2.5 transition ${
                      active
                        ? "bg-indigo-50 text-indigo-950 ring-1 ring-indigo-200 dark:bg-indigo-950/50 dark:text-indigo-100 dark:ring-indigo-900"
                        : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-900"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onSelectSession(session.id);
                        onClose();
                      }}
                      className="min-w-0 flex-1 text-left"
                    >
                      <p className="truncate text-sm font-medium">
                        {session.topic}
                      </p>
                      <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                        <span className="inline-flex items-center gap-1 capitalize">
                          {session.difficulty}
                        </span>
                        <span>•</span>
                        <span className="inline-flex items-center gap-0.5">
                          <MessageSquare className="h-3 w-3" />
                          {session.messages.length}
                        </span>
                        {latestAttempt ? (
                          <span className="inline-flex items-center gap-0.5 rounded bg-emerald-100 px-1.5 py-0.5 font-medium text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300">
                            <CheckCircle2 className="h-2.5 w-2.5" />
                            {latestAttempt.score}/{latestAttempt.total}
                          </span>
                        ) : null}
                      </div>
                    </button>
                    {sessions.length > 1 ? (
                      <button
                        type="button"
                        onClick={() => onDeleteSession(session.id)}
                        className="rounded-lg p-1 text-slate-400 opacity-0 transition group-hover:opacity-100 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/50 dark:hover:text-rose-400"
                        aria-label={`Delete ${session.topic}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>

        <div className="border-t border-slate-200 px-4 py-3 text-[11px] text-slate-500 dark:border-slate-800 dark:text-slate-400">
          Sessions are saved locally in your browser via{" "}
          <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[10px] dark:bg-slate-900">
            localStorage
          </code>
          .
        </div>
      </aside>
    </>
  );
}
