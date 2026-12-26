"use client";

import { useEffect, useRef, useState } from "react";
import { HelpCircle, Send, Sparkles, Loader2 } from "lucide-react";
import type { ChatMessage, ConceptCoverage } from "@/lib/types";
import { ConceptTracker } from "./ConceptTracker";
import { RichText } from "./RichText";

interface TutorChatPanelProps {
  topic: string;
  messages: ChatMessage[];
  concepts: ConceptCoverage[];
  loading: boolean;
  error: string | null;
  draft: string;
  onDraftChange: (value: string) => void;
  onSendMessage: (content: string) => void;
  onSwitchToQuiz: () => void;
}

const QUICK_PROMPTS = [
  "I'm not sure — can you give me a hint?",
  "Can you ask me a deeper question about this?",
  "Let me check my understanding with an example.",
];

export function TutorChatPanel({
  topic,
  messages,
  concepts,
  loading,
  error,
  draft,
  onDraftChange,
  onSendMessage,
  onSwitchToQuiz,
}: TutorChatPanelProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const [showTips, setShowTips] = useState(false);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed || loading) return;
    onSendMessage(trimmed);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <ConceptTracker
        concepts={concepts}
        onSelectConcept={(term) =>
          onDraftChange(`Can you ask me a question about ${term} in ${topic}?`)
        }
      />
      <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
        <div className="mx-auto flex max-w-3xl flex-col gap-5">
          {messages.map((msg) => {
            const isUser = msg.role === "user";
            return (
              <div
                key={msg.id}
                className={`flex ${isUser ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-relaxed shadow-sm sm:max-w-[80%] ${
                    isUser
                      ? "bg-indigo-600 text-white"
                      : "border border-slate-200 bg-white text-slate-800 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100"
                  }`}
                >
                  {!isUser ? (
                    <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold text-indigo-600 dark:text-indigo-400">
                      <Sparkles className="h-3.5 w-3.5" />
                      Study Tutor
                    </div>
                  ) : null}

                  <RichText text={msg.content} />

                  {msg.followUpQuestion ? (
                    <div className="mt-3 rounded-xl border border-amber-200/80 bg-amber-50/80 p-3 text-slate-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
                      <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold text-amber-800 dark:text-amber-300">
                        <HelpCircle className="h-3.5 w-3.5" />
                        Question to think about
                      </div>
                      <p className="text-sm font-medium">
                        <RichText text={msg.followUpQuestion} />
                      </p>
                    </div>
                  ) : null}
                </div>
              </div>
            );
          })}

          {loading ? (
            <div className="flex justify-start">
              <div className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-500 shadow-sm dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
                <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
                Thinking of a helpful question...
              </div>
            </div>
          ) : null}

          {error ? (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
              {error}
            </div>
          ) : null}

          <div ref={bottomRef} />
        </div>
      </div>

      <div className="border-t border-slate-200 bg-white/90 px-4 py-3 backdrop-blur sm:px-6 dark:border-slate-800 dark:bg-slate-950/90">
        <div className="mx-auto max-w-3xl space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                disabled={loading}
                onClick={() => onSendMessage(prompt)}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:border-indigo-700 dark:hover:bg-indigo-950/50"
              >
                {prompt}
              </button>
            ))}
            <button
              type="button"
              onClick={onSwitchToQuiz}
              className="rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700 transition hover:bg-indigo-100 dark:border-indigo-800 dark:bg-indigo-950/60 dark:text-indigo-300"
            >
              Quiz me on {topic} →
            </button>
            <button
              type="button"
              onClick={() => setShowTips((v) => !v)}
              className="ml-auto text-xs text-slate-400 hover:text-slate-600 dark:hover:text-slate-300"
            >
              {showTips ? "Hide tips" : "Tips"}
            </button>
          </div>

          {showTips ? (
            <p className="rounded-lg bg-slate-100 px-3 py-2 text-xs text-slate-600 dark:bg-slate-900 dark:text-slate-400">
              Answer in your own words even if it feels rough — the tutor tracks
              which ideas from your notes you&apos;ve covered and nudges you on
              anything missing. Press <kbd className="font-mono">Enter</kbd> to
              send or <kbd className="font-mono">Shift+Enter</kbd> for a new
              line.
            </p>
          ) : null}

          <form onSubmit={handleSubmit} className="flex items-end gap-2">
            <textarea
              value={draft}
              onChange={(e) => onDraftChange(e.target.value)}
              onKeyDown={handleKeyDown}
              rows={2}
              placeholder={`Explain your thinking about ${topic}, or ask a question...`}
              className="flex-1 resize-none rounded-xl border border-slate-300 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-900 outline-none transition focus:border-indigo-500 focus:bg-white focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:focus:bg-slate-950"
            />
            <button
              type="submit"
              disabled={!draft.trim() || loading}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
              aria-label="Send message"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
