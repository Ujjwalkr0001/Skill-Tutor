"use client";

import { useState } from "react";
import {
  CheckCircle2,
  Lightbulb,
  Loader2,
  MessageSquarePlus,
  RefreshCw,
  XCircle,
} from "lucide-react";
import type { QuizAttempt, QuizQuestion } from "@/lib/types";
import { RichText } from "./RichText";

interface QuizPanelProps {
  topic: string;
  questions: QuizQuestion[];
  attempts: QuizAttempt[];
  loading: boolean;
  error: string | null;
  onGenerateQuiz: (count: number) => void;
  onRecordAttempt: (attempt: {
    score: number;
    total: number;
    answers: Record<string, string | number>;
  }) => void;
  onAskTutor: (prompt: string) => void;
}

export function QuizPanel({
  topic,
  questions,
  attempts,
  loading,
  error,
  onGenerateQuiz,
  onRecordAttempt,
  onAskTutor,
}: QuizPanelProps) {
  const [questionCount, setQuestionCount] = useState(4);
  const [answers, setAnswers] = useState<Record<string, string | number>>({});
  const [revealedHints, setRevealedHints] = useState<Record<string, boolean>>(
    {}
  );
  const [submitted, setSubmitted] = useState(false);

  const handleGenerate = () => {
    setAnswers({});
    setRevealedHints({});
    setSubmitted(false);
    onGenerateQuiz(questionCount);
  };

  const handleCheckAnswers = () => {
    let score = 0;
    for (const q of questions) {
      if (q.type === "mcq") {
        if (answers[q.id] === q.correctOptionIndex) score += 1;
      } else if (
        typeof answers[q.id] === "string" &&
        (answers[q.id] as string).trim().length >= 12
      ) {
        score += 1;
      }
    }
    setSubmitted(true);
    onRecordAttempt({ score, total: questions.length, answers });
  };

  const answeredCount = questions.filter((q) => {
    const val = answers[q.id];
    if (typeof val === "number") return true;
    return typeof val === "string" && val.trim().length > 0;
  }).length;

  const latestScore = submitted
    ? questions.reduce((acc, q) => {
        if (q.type === "mcq") {
          return acc + (answers[q.id] === q.correctOptionIndex ? 1 : 0);
        }
        return (
          acc +
          (typeof answers[q.id] === "string" &&
          (answers[q.id] as string).trim().length >= 12
            ? 1
            : 0)
        );
      }, 0)
    : null;

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Active Recall Quiz: {topic}
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Questions are built from your topic and pasted notes. Check your
              answers to see explanations.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={questionCount}
              onChange={(e) => setQuestionCount(Number(e.target.value))}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              aria-label="Number of questions"
            >
              <option value={3}>3 questions</option>
              <option value={4}>4 questions</option>
              <option value={6}>6 questions</option>
            </select>
            <button
              type="button"
              onClick={handleGenerate}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-50"
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              {questions.length > 0 ? "Regenerate Quiz" : "Generate Quiz"}
            </button>
          </div>
        </div>

        {error ? (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
            {error}
          </div>
        ) : null}

        {submitted && latestScore !== null ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 px-5 py-4 dark:border-emerald-900 dark:bg-emerald-950/30">
            <div>
              <p className="text-sm font-semibold text-emerald-900 dark:text-emerald-200">
                Quiz complete — {latestScore} / {questions.length}
              </p>
              <p className="text-xs text-emerald-700 dark:text-emerald-300">
                Short-answer prompts count as complete when you write an
                explanation; review the sample answers below.
              </p>
            </div>
            <button
              type="button"
              onClick={handleGenerate}
              className="rounded-lg border border-emerald-300 bg-white px-3 py-1.5 text-xs font-medium text-emerald-800 hover:bg-emerald-100 dark:border-emerald-800 dark:bg-slate-900 dark:text-emerald-300"
            >
              Try another set
            </button>
          </div>
        ) : null}

        {questions.length === 0 && !loading ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white/70 px-6 py-12 text-center dark:border-slate-700 dark:bg-slate-900/50">
            <p className="text-sm font-medium text-slate-800 dark:text-slate-200">
              Ready to test your understanding of {topic}?
            </p>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Generate a quick mix of multiple-choice and short-answer questions
              based on your notes.
            </p>
            <button
              type="button"
              onClick={handleGenerate}
              className="mt-4 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              Generate {questionCount} Questions
            </button>
          </div>
        ) : null}

        <div className="space-y-4">
          {questions.map((q, idx) => {
            const selected = answers[q.id];
            const isCorrect =
              submitted &&
              q.type === "mcq" &&
              selected === q.correctOptionIndex;
            const isWrong =
              submitted &&
              q.type === "mcq" &&
              selected !== q.correctOptionIndex;

            return (
              <div
                key={q.id}
                className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
              >
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                      Q{idx + 1}
                    </span>
                    <span className="text-xs font-medium text-indigo-600 dark:text-indigo-400">
                      {q.concept}
                    </span>
                  </div>
                  <span className="text-[11px] text-slate-400 uppercase">
                    {q.type === "mcq" ? "Multiple Choice" : "Short Answer"}
                  </span>
                </div>

                <p className="text-sm leading-relaxed font-medium text-slate-900 dark:text-slate-100">
                  <RichText text={q.prompt} />
                </p>

                {q.type === "mcq" && q.options ? (
                  <div className="mt-4 space-y-2">
                    {q.options.map((opt, optIdx) => {
                      const chosen = selected === optIdx;
                      const isAnswerKey = optIdx === q.correctOptionIndex;

                      let style =
                        "border-slate-200 bg-slate-50 text-slate-800 hover:border-indigo-300 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200";
                      if (submitted) {
                        if (isAnswerKey) {
                          style =
                            "border-emerald-400 bg-emerald-50 text-emerald-900 dark:border-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-200";
                        } else if (chosen && !isAnswerKey) {
                          style =
                            "border-rose-400 bg-rose-50 text-rose-900 dark:border-rose-700 dark:bg-rose-950/40 dark:text-rose-200";
                        }
                      } else if (chosen) {
                        style =
                          "border-indigo-500 bg-indigo-50 text-indigo-950 ring-1 ring-indigo-500 dark:border-indigo-500 dark:bg-indigo-950/60 dark:text-indigo-100";
                      }

                      return (
                        <button
                          key={optIdx}
                          type="button"
                          disabled={submitted}
                          onClick={() =>
                            setAnswers((prev) => ({ ...prev, [q.id]: optIdx }))
                          }
                          className={`flex w-full items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left text-sm transition ${style}`}
                        >
                          <span>{opt}</span>
                          {submitted && isAnswerKey ? (
                            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                          ) : null}
                          {submitted && chosen && !isAnswerKey ? (
                            <XCircle className="h-4 w-4 shrink-0 text-rose-600" />
                          ) : null}
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <textarea
                    rows={3}
                    disabled={submitted}
                    value={typeof selected === "string" ? selected : ""}
                    onChange={(e) =>
                      setAnswers((prev) => ({
                        ...prev,
                        [q.id]: e.target.value,
                      }))
                    }
                    placeholder="Write your answer in your own words..."
                    className="mt-4 w-full resize-none rounded-xl border border-slate-300 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:bg-white focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-75 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                  />
                )}

                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={() =>
                      setRevealedHints((prev) => ({
                        ...prev,
                        [q.id]: !prev[q.id],
                      }))
                    }
                    className="inline-flex items-center gap-1 text-xs font-medium text-amber-700 hover:underline dark:text-amber-400"
                  >
                    <Lightbulb className="h-3.5 w-3.5" />
                    {revealedHints[q.id] ? "Hide hint" : "Show hint"}
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      onAskTutor(
                        `Can you help me think through this quiz question on ${topic}: "${q.prompt.replace(/\n/g, " ")}"`
                      )
                    }
                    className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline dark:text-indigo-400"
                  >
                    <MessageSquarePlus className="h-3.5 w-3.5" />
                    Ask tutor about this
                  </button>
                </div>

                {revealedHints[q.id] ? (
                  <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                    <strong>Hint:</strong> {q.hint}
                  </p>
                ) : null}

                {submitted ? (
                  <div
                    className={`mt-3 rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                      isCorrect
                        ? "bg-emerald-50 text-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200"
                        : isWrong
                          ? "bg-rose-50 text-rose-900 dark:bg-rose-950/30 dark:text-rose-200"
                          : "bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-200"
                    }`}
                  >
                    <p>
                      <strong>Explanation:</strong> {q.explanation}
                    </p>
                    {q.type === "short_answer" && q.sampleAnswer ? (
                      <p className="mt-1">
                        <strong>Target idea:</strong> {q.sampleAnswer}
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>

        {questions.length > 0 && !submitted ? (
          <div className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white px-5 py-3.5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <span className="text-xs text-slate-500 dark:text-slate-400">
              {answeredCount} of {questions.length} answered
            </span>
            <button
              type="button"
              onClick={handleCheckAnswers}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
            >
              Check Answers
            </button>
          </div>
        ) : null}

        {attempts.length > 0 ? (
          <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <h3 className="text-xs font-semibold tracking-wider text-slate-500 uppercase">
              Recent Attempts
            </h3>
            <ul className="mt-2 divide-y divide-slate-100 text-xs dark:divide-slate-800">
              {[...attempts]
                .reverse()
                .slice(0, 5)
                .map((attempt) => (
                  <li
                    key={attempt.id}
                    className="flex items-center justify-between py-2 text-slate-600 dark:text-slate-300"
                  >
                    <span className="capitalize">
                      {attempt.difficulty} quiz
                    </span>
                    <span className="font-semibold text-slate-900 dark:text-slate-100">
                      {attempt.score} / {attempt.total}
                    </span>
                  </li>
                ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}
