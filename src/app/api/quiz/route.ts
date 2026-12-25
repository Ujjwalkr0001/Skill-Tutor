import { NextResponse } from "next/server";
import { generateQuizQuestions } from "@/lib/tutor-engine";
import type { Difficulty, QuizRequestBody } from "@/lib/types";

const ALLOWED_DIFFICULTIES: Difficulty[] = [
  "beginner",
  "intermediate",
  "advanced",
];

export async function POST(request: Request) {
  try {
    const body = (await request.json()) as Partial<QuizRequestBody>;
    const topic = typeof body.topic === "string" ? body.topic.trim() : "";

    if (!topic) {
      return NextResponse.json(
        { error: "Please provide a topic before generating a quiz." },
        { status: 400 }
      );
    }

    const difficulty: Difficulty =
      body.difficulty && ALLOWED_DIFFICULTIES.includes(body.difficulty)
        ? body.difficulty
        : "beginner";

    const count =
      typeof body.count === "number" && Number.isFinite(body.count)
        ? body.count
        : 4;

    const questions = generateQuizQuestions({
      topic,
      notes: typeof body.notes === "string" ? body.notes : "",
      difficulty,
      count,
    });

    return NextResponse.json({
      questions,
      provider: "local-socratic",
    });
  } catch {
    return NextResponse.json(
      { error: "Invalid request payload." },
      { status: 400 }
    );
  }
}
