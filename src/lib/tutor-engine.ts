import type {
  ChatMessage,
  ConceptCoverage,
  Difficulty,
  QuizQuestion,
  TutorResponseBody,
} from "./types";

const STOP_WORDS = new Set([
  "about",
  "above",
  "after",
  "again",
  "against",
  "because",
  "before",
  "being",
  "below",
  "between",
  "could",
  "during",
  "first",
  "found",
  "great",
  "their",
  "there",
  "these",
  "thing",
  "think",
  "those",
  "through",
  "under",
  "using",
  "where",
  "which",
  "while",
  "within",
  "without",
  "would",
  "should",
  "other",
  "into",
  "from",
  "that",
  "this",
  "with",
  "have",
  "will",
  "they",
  "when",
  "what",
  "your",
  "more",
  "also",
  "than",
  "then",
  "them",
  "some",
  "only",
  "such",
  "many",
  "most",
  "very",
  "like",
  "just",
  "been",
  "were",
  "make",
  "made",
  "over",
  "each",
  "does",
  "into",
  "used",
  "uses",
  "into",
  "called",
]);

export function extractSentences(notes: string): string[] {
  return notes
    .replace(/\r\n/g, "\n")
    .split(/(?<=[.!?])\s+|\n+/)
    .map((s) => s.trim().replace(/^[-*•]\s*/, ""))
    .filter((s) => s.length >= 20);
}

export function extractKeyTerms(text: string, limit = 8): string[] {
  const counts = new Map<string, number>();
  const words = text.match(/[A-Za-z][A-Za-z0-9-]{3,}/g) ?? [];

  for (const raw of words) {
    const word = raw.toLowerCase();
    if (STOP_WORDS.has(word)) continue;
    counts.set(word, (counts.get(word) ?? 0) + 1);
  }

  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || b[0].length - a[0].length)
    .slice(0, limit)
    .map(([word]) => word);
}

function capitalize(text: string): string {
  if (!text) return text;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function difficultyPromptLabel(difficulty: Difficulty): string {
  switch (difficulty) {
    case "beginner":
      return "in simple, everyday words";
    case "intermediate":
      return "connecting the core ideas together";
    case "advanced":
      return "including edge cases, trade-offs, or deeper reasoning";
  }
}

function isConfusedOrAskingHint(message: string): boolean {
  const lower = message.toLowerCase();
  return /\b(don't know|dont know|not sure|confused|stuck|hint|help|explain|lost|no idea)\b/.test(
    lower
  );
}

export function getConceptCoverage(params: {
  topic: string;
  notes?: string;
  messages: Pick<ChatMessage, "role" | "content">[];
  limit?: number;
}): ConceptCoverage[] {
  const topic = params.topic.trim();
  const notes = (params.notes ?? "").trim();
  const limit = params.limit ?? 6;
  const topicWords = new Set(extractKeyTerms(topic, 6));
  const noteTerms = extractKeyTerms(notes, limit + 4).filter(
    (term) => !topicWords.has(term)
  );
  const terms = (noteTerms.length > 0 ? noteTerms : extractKeyTerms(topic, limit)).slice(
    0,
    limit
  );

  const combinedUserText = params.messages
    .filter((m) => m.role === "user")
    .map((m) => m.content.toLowerCase())
    .join(" ");

  return terms.map((term) => ({
    term,
    covered: combinedUserText.includes(term.toLowerCase()),
  }));
}

/**
 * Generates a Socratic tutor reply.
 *
 * Swap this function's implementation with a real LLM call (e.g. Sarvam AI,
 * OpenAI, or Gemini) using server-side env vars once API keys are configured.
 */
export function generateTutorReply(params: {
  topic: string;
  notes?: string;
  difficulty: Difficulty;
  messages: Pick<ChatMessage, "role" | "content">[];
}): TutorResponseBody {
  const topic = params.topic.trim() || "this topic";
  const notes = (params.notes ?? "").trim();
  const sentences = extractSentences(notes);
  const concepts = getConceptCoverage({
    topic,
    notes,
    messages: params.messages,
  });
  const keyTerms = concepts.map((c) => c.term);
  const userMessages = params.messages.filter((m) => m.role === "user");
  const latestUser = userMessages[userMessages.length - 1]?.content.trim() ?? "";
  const turn = userMessages.length;

  const focusTerm = keyTerms[turn % Math.max(keyTerms.length, 1)] ?? topic;
  const focusSentence =
    sentences.length > 0 ? sentences[(turn - 1) % sentences.length] : null;
  const depthHint = difficultyPromptLabel(params.difficulty);

  if (userMessages.length === 0) {
    const opener = focusSentence
      ? `Great topic! I've read your notes on **${topic}**. Before I break anything down, let's check what already feels clear to you.`
      : `Let's explore **${topic}** together! I'll guide you with questions so you build a lasting understanding rather than just memorizing.`;
    return {
      reply: opener,
      followUpQuestion: `In your own words (${depthHint}), what is the main problem or idea that ${topic} is about?`,
      concepts,
      provider: "local-socratic",
    };
  }

  if (isConfusedOrAskingHint(latestUser)) {
    const hint = focusSentence
      ? `No worries at all — being stuck is part of learning. Here's a small clue from your notes: "${focusSentence}"`
      : `That's totally fine — let's make it smaller. Try thinking about **${topic}** as a simple cause-and-effect chain: what goes in, what happens in the middle, and what comes out?`;

    return {
      reply: hint,
      followUpQuestion: `Using just that clue, how would you describe the role of **${focusTerm}** in one short sentence?`,
      concepts,
      provider: "local-socratic",
    };
  }

  const matchedTerms = keyTerms.filter((term) =>
    latestUser.toLowerCase().includes(term.toLowerCase())
  );
  const missingTerms = concepts
    .filter((concept) => !concept.covered)
    .map((concept) => concept.term);
  const nextTerm = missingTerms[0] ?? focusTerm;
  const wordCount = latestUser.split(/\s+/).filter(Boolean).length;

  if (wordCount < 6) {
    return {
      reply: `You're on the right track by starting with "${latestUser}". Pushing a little further will make this click much more deeply.`,
      followUpQuestion: `Can you expand on that ${depthHint} — specifically, *why* does it happen or how does it connect to **${nextTerm}**?`,
      concepts,
      provider: "local-socratic",
    };
  }

  const praise =
    matchedTerms.length > 0
      ? `Nice connection — you brought in **${matchedTerms
          .slice(0, 2)
          .join(" and ")}**, which shows you're thinking through the real mechanics of ${topic}.`
      : `That's a thoughtful explanation of ${topic}. I like that you're putting it into your own words.`;

  const nudgeOptions = [
    {
      reply: `${praise} To stress-test your understanding, let's look at one detail you haven't mentioned yet: **${nextTerm}**.`,
      followUpQuestion: `How would you connect **${nextTerm}** to what you just explained?`,
    },
    {
      reply: `${praise} A great way to verify mastery is to imagine what changes when one part is removed.`,
      followUpQuestion: `What do you think would break or change in **${topic}** if **${nextTerm}** were missing or worked differently?`,
    },
    {
      reply: `${praise} Let's try transferring this idea outside the textbook.`,
      followUpQuestion: `Can you give a real-world example or analogy for **${topic}** (${depthHint})?`,
    },
  ];

  const choice = nudgeOptions[(turn - 1) % nudgeOptions.length];
  return {
    ...choice,
    concepts,
    provider: "local-socratic",
  };
}

function makeBlankSentence(sentence: string, term: string): string {
  const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return sentence.replace(new RegExp(`\\b${escaped}\\b`, "i"), "________");
}

function buildDistractors(
  target: string,
  pool: string[],
  fallbackTerms: string[]
): string[] {
  const candidates = [...pool, ...fallbackTerms].filter(
    (item) => item.toLowerCase() !== target.toLowerCase()
  );
  const unique: string[] = [];
  for (const item of candidates) {
    if (!unique.some((u) => u.toLowerCase() === item.toLowerCase())) {
      unique.push(item);
    }
    if (unique.length === 3) break;
  }
  return unique.slice(0, 3);
}

/**
 * Generates active-recall quiz questions from the active topic & optional notes.
 *
 * Replace with an LLM call when integrating Sarvam AI or another model API.
 */
export function generateQuizQuestions(params: {
  topic: string;
  notes?: string;
  difficulty: Difficulty;
  count?: number;
}): QuizQuestion[] {
  const topic = params.topic.trim() || "this topic";
  const notes = (params.notes ?? "").trim();
  const count = Math.min(Math.max(params.count ?? 4, 2), 8);
  const sentences = extractSentences(notes);
  const keyTerms = extractKeyTerms(`${topic} ${notes}`, 10);
  const fallbackDistractors = [
    "equilibrium",
    "catalyst",
    "feedback loop",
    "baseline variable",
    "conservation law",
    "compression",
  ];

  const questions: QuizQuestion[] = [];

  for (let i = 0; i < sentences.length && questions.length < count - 1; i++) {
    const sentence = sentences[i];
    const sentenceTerms = extractKeyTerms(sentence, 4).filter(
      (t) => t.toLowerCase() !== topic.toLowerCase()
    );
    const target = sentenceTerms[0];
    if (!target) continue;

    const blanked = makeBlankSentence(sentence, target);
    if (blanked === sentence) continue;

    const distractors = buildDistractors(target, keyTerms, fallbackDistractors);
    const rawOptions = [target, ...distractors].map(capitalize);
    const shift = (i + target.length) % rawOptions.length;
    const options = rawOptions.map(
      (_, idx) => rawOptions[(idx + shift) % rawOptions.length]
    );
    const correctOptionIndex = options.findIndex(
      (opt) => opt.toLowerCase() === target.toLowerCase()
    );

    questions.push({
      id: `q-${questions.length + 1}`,
      type: "mcq",
      concept: capitalize(target),
      prompt: `Fill in the blank based on your ${topic} notes:\n"${blanked}"`,
      options,
      correctOptionIndex,
      hint: `Look for the term related to ${topic} that makes the sentence logically complete.`,
      explanation: `The original statement from your notes is: "${sentence}"`,
    });
  }

  const genericTemplates: Omit<QuizQuestion, "id">[] = [
    {
      type: "short_answer",
      concept: `Core mechanism`,
      prompt: `In 2–3 sentences, explain the core idea of **${topic}** as if you were teaching a classmate who has never heard of it before.`,
      sampleAnswer:
        sentences[0] ??
        `A strong answer defines ${topic}, names its key parts, and explains why it matters.`,
      hint: `Start with a plain-language definition, then describe one key step or example.`,
      explanation:
        sentences[0] ??
        `Teaching a concept back in simple terms reveals exactly which parts of ${topic} are solid and which need another look.`,
    },
    {
      type: "mcq",
      concept: `${topic} fundamentals`,
      prompt: `Which study strategy best shows you truly understand **${topic}** (${params.difficulty})?`,
      options: [
        `Explaining ${topic} in your own words and answering "why" questions about it`,
        `Re-reading the exact definition three times without testing yourself`,
        `Highlighting every sentence in the notes`,
        `Memorizing isolated keywords without connecting them`,
      ],
      correctOptionIndex: 0,
      hint: "Think about active recall versus passive review.",
      explanation: `Deep understanding of ${topic} comes from retrieving ideas in your own words and tracing cause-and-effect relationships.`,
    },
    {
      type: "short_answer",
      concept: "Edge case & application",
      prompt: `Give one real-world example of **${topic}** and describe what would happen if one of its key conditions changed.`,
      sampleAnswer: `Connect ${topic} to a concrete scenario and trace one cause-and-effect change clearly.`,
      hint: `Think about where you've seen ${topic} in everyday life, technology, or nature.`,
      explanation: `Applying ${topic} to a concrete scenario strengthens transfer and prepares you for unfamiliar exam questions.`,
    },
    {
      type: "mcq",
      concept: "Connecting ideas",
      prompt: `When reviewing **${topic}**, what is the most helpful question to ask yourself after reading a paragraph?`,
      options: [
        `"How does this connect to the main idea, and what question could test it?"`,
        `"How many lines long is this paragraph?"`,
        `"Can I copy this word-for-word?"`,
        `"Should I skip examples and only read titles?"`,
      ],
      correctOptionIndex: 0,
      hint: "Effective self-questioning links new facts to bigger concepts.",
      explanation: `Generating connections and self-test questions turns passive reading into durable understanding of ${topic}.`,
    },
  ];

  let templateIdx = 0;
  while (questions.length < count) {
    const template = genericTemplates[templateIdx % genericTemplates.length];
    templateIdx += 1;
    questions.push({
      id: `q-${questions.length + 1}`,
      ...template,
    });
  }

  return questions.slice(0, count);
}
