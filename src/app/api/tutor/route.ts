import { NextResponse } from "next/server";
import { generateTutorReply } from "@/lib/tutor-engine";
import type { Difficulty, TutorRequestBody } from "@/lib/types";

const ALLOWED_DIFFICULTIES: Difficulty[] = [
  "beginner",
  "intermediate",
  "advanced",
];

export async function POST(request: Request) {
  try {
    const body = (await request.json()) as Partial<TutorRequestBody>;
    const topic = typeof body.topic === "string" ? body.topic.trim() : "";

    if (!topic) {
      return NextResponse.json(
        { error: "Please provide a topic to study." },
        { status: 400 }
      );
    }

    const difficulty: Difficulty =
      body.difficulty && ALLOWED_DIFFICULTIES.includes(body.difficulty)
        ? body.difficulty
        : "beginner";

    const messages = Array.isArray(body.messages)
      ? body.messages.filter(
          (m) =>
            m &&
            (m.role === "user" || m.role === "assistant") &&
            typeof m.content === "string"
        )
      : [];

    const result = generateTutorReply({
      topic,
      notes: typeof body.notes === "string" ? body.notes : "",
      difficulty,
      messages,
    });

    return NextResponse.json(result);
  } catch {
    return NextResponse.json(
      { error: "Invalid request payload." },
      { status: 400 }
    );
  }
}
