"use client";

import { CheckCircle2, Circle } from "lucide-react";
import type { ConceptCoverage } from "@/lib/types";

interface ConceptTrackerProps {
  concepts: ConceptCoverage[];
  onSelectConcept: (term: string) => void;
}

export function ConceptTracker({
  concepts,
  onSelectConcept,
}: ConceptTrackerProps) {
  if (concepts.length === 0) return null;

  const coveredCount = concepts.filter((c) => c.covered).length;
  const percent = Math.round((coveredCount / concepts.length) * 100);

  return (
    <div className="border-b border-slate-200 bg-white/80 px-4 py-2.5 sm:px-6 dark:border-slate-800 dark:bg-slate-950/80">
      <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-x-3 gap-y-2">
        <div className="flex items-center gap-2 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
          <span>
            Concepts {coveredCount}/{concepts.length}
          </span>
          <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
            <div
              className="h-full rounded-full bg-emerald-500 transition-all duration-300"
              style={{ width: `${percent}%` }}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {concepts.map((concept) => (
            <button
              key={concept.term}
              type="button"
              onClick={() => onSelectConcept(concept.term)}
              title={
                concept.covered
                  ? `Already mentioned — click to explore "${concept.term}" further`
                  : `Click to ask about "${concept.term}"`
              }
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium capitalize transition ${
                concept.covered
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
                  : "border-slate-200 bg-slate-50 text-slate-600 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:border-indigo-700"
              }`}
            >
              {concept.covered ? (
                <CheckCircle2 className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <Circle className="h-3 w-3 text-slate-400" />
              )}
              {concept.term}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
