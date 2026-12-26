import type { ConceptCoverage, StudySession } from "./types";

export function slugifyTopic(topic: string): string {
  const slug = topic
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return slug || "study-session";
}

export function formatSessionAsMarkdown(
  session: StudySession,
  concepts: ConceptCoverage[] = []
): string {
  const lines: string[] = [
    `# ${session.topic}`,
    "",
    `- **Difficulty:** ${session.difficulty}`,
    `- **Updated:** ${new Date(session.updatedAt).toLocaleString()}`,
    "",
  ];

  if (session.notes.trim()) {
    lines.push("## Study Notes", "", session.notes.trim(), "");
  }

  if (concepts.length > 0) {
    lines.push("## Key Concepts", "");
    for (const concept of concepts) {
      lines.push(`- [${concept.covered ? "x" : " "}] ${concept.term}`);
    }
    lines.push("");
  }

  if (session.messages.length > 0) {
    lines.push("## Tutor Conversation", "");
    for (const msg of session.messages) {
      const speaker = msg.role === "user" ? "Student" : "Study Tutor";
      lines.push(`### ${speaker}`, "", msg.content.trim());
      if (msg.followUpQuestion) {
        lines.push("", `> **Question:** ${msg.followUpQuestion.trim()}`);
      }
      lines.push("");
    }
  }

  if (session.quizAttempts.length > 0) {
    lines.push("## Quiz Attempts", "");
    for (const attempt of session.quizAttempts) {
      lines.push(
        `- **${attempt.score}/${attempt.total}** (${attempt.difficulty}) — ${new Date(
          attempt.completedAt
        ).toLocaleString()}`
      );
    }
    lines.push("");
  }

  return lines.join("\n");
}

export function downloadSessionMarkdown(
  session: StudySession,
  concepts: ConceptCoverage[] = []
): void {
  if (typeof window === "undefined") return;
  const markdown = formatSessionAsMarkdown(session, concepts);
  const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${slugifyTopic(session.topic)}-study-notes.md`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
