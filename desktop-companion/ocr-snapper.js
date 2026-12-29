/**
 * Exact & context-aware local OCR word-box snapping with bounded frame-hash cache.
 * Pure JS (zero external dependencies) for Electron ANNOTATION_ONLY helper.
 */

const MAX_OCR_CACHE_ENTRIES = 6;
const _ocrCache = new Map();

function normalizeToken(value) {
  return String(value || "")
    .normalize("NFKC")
    .toLowerCase()
    .replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "")
    .trim();
}

function tokenizePhrase(value) {
  return String(value || "")
    .normalize("NFKC")
    .split(/\s+/)
    .map(normalizeToken)
    .filter(Boolean);
}

function boxCenter(box) {
  return {
    cx: (Number(box.nx1) + Number(box.nx2)) / 2,
    cy: (Number(box.ny1) + Number(box.ny2)) / 2,
  };
}

function centerDistance(a, b) {
  const ca = boxCenter(a);
  const cb = boxCenter(b);
  return Math.hypot(ca.cx - cb.cx, ca.cy - cb.cy);
}

function getCachedOcrWords(frameHash) {
  if (!frameHash || !_ocrCache.has(frameHash)) return null;
  const words = _ocrCache.get(frameHash);
  // Refresh LRU order.
  _ocrCache.delete(frameHash);
  _ocrCache.set(frameHash, words);
  return words;
}

function setCachedOcrWords(frameHash, words) {
  if (!frameHash || !Array.isArray(words)) return;
  _ocrCache.delete(frameHash);
  _ocrCache.set(frameHash, words);
  while (_ocrCache.size > MAX_OCR_CACHE_ENTRIES) {
    const oldest = _ocrCache.keys().next().value;
    _ocrCache.delete(oldest);
  }
}

function clearOcrCache() {
  _ocrCache.clear();
}

function buildPhraseCandidates(words, targetTokens) {
  if (!targetTokens.length || !Array.isArray(words) || !words.length) return [];
  const k = targetTokens.length;
  const normWords = words.map((w) => ({
    ...w,
    norm: normalizeToken(w.text),
    h: Math.max(0.005, Number(w.ny2) - Number(w.ny1)),
    cy: (Number(w.ny1) + Number(w.ny2)) / 2,
  }));

  const exact = [];
  for (let i = 0; i <= normWords.length - k; i++) {
    let ok = true;
    for (let j = 0; j < k; j++) {
      if (normWords[i + j].norm !== targetTokens[j]) {
        ok = false;
        break;
      }
    }
    if (!ok) continue;
    // Multi-word tokens must sit roughly on the same horizontal row.
    if (k > 1) {
      let sameRow = true;
      for (let j = 1; j < k; j++) {
        const prev = normWords[i + j - 1];
        const curr = normWords[i + j];
        if (Math.abs(curr.cy - prev.cy) > Math.max(prev.h, curr.h) * 1.1) {
          sameRow = false;
          break;
        }
        const hGap = Number(curr.nx1) - Number(prev.nx2);
        if (hGap < -0.02 || hGap > 0.08) {
          sameRow = false;
          break;
        }
      }
      if (!sameRow) continue;
    }
    const slice = normWords.slice(i, i + k);
    exact.push({
      text: slice.map((w) => w.text).join(" "),
      nx1: Math.min(...slice.map((w) => Number(w.nx1))),
      ny1: Math.min(...slice.map((w) => Number(w.ny1))),
      nx2: Math.max(...slice.map((w) => Number(w.nx2))),
      ny2: Math.max(...slice.map((w) => Number(w.ny2))),
      match_kind: k === 1 ? "exact_token" : "exact_phrase",
    });
  }
  return exact;
}

function clampBox(box) {
  const nx1 = Math.max(0, Math.min(0.999, Number(box.nx1)));
  const ny1 = Math.max(0, Math.min(0.999, Number(box.ny1)));
  const nx2 = Math.max(nx1 + 0.004, Math.min(1, Number(box.nx2)));
  const ny2 = Math.max(ny1 + 0.004, Math.min(1, Number(box.ny2)));
  return {
    nx1: Math.round(nx1 * 10000) / 10000,
    ny1: Math.round(ny1 * 10000) / 10000,
    nx2: Math.round(nx2 * 10000) / 10000,
    ny2: Math.round(ny2 * 10000) / 10000,
  };
}

/**
 * Snap one requested target label against local OCR words.
 * - Strict single-character matching: exact token only, never substring.
 * - Never relies solely on distance to Gemma's hint box when only 1 exact match exists.
 * - For duplicate exact matches, uses Gemma's hint box center as a tie-breaker and
 *   rejects genuinely ambiguous ties (delta distance < 0.03).
 */
const _GENERIC_UI_SUFFIXES = new Set([
  "tab", "button", "btn", "icon", "menu", "panel", "tool", "option",
  "field", "bar", "link", "item", "control", "controls", "section",
]);

function snapLabelToOcrWords(label, ocrWords, hintBox = null) {
  let targetTokens = tokenizePhrase(label);
  if (!targetTokens.length) {
    return { snapped: false, reason: "empty_label", box: null, match_count: 0 };
  }
  let candidates = buildPhraseCandidates(ocrWords, targetTokens);
  if (candidates.length === 0 && targetTokens.length > 1) {
    // Strip trailing generic UI descriptor ("Data tab" -> "Data", "Text icon" -> "Text").
    const trimmed = [...targetTokens];
    while (trimmed.length > 1 && _GENERIC_UI_SUFFIXES.has(trimmed[trimmed.length - 1])) {
      trimmed.pop();
    }
    if (trimmed.length < targetTokens.length) {
      targetTokens = trimmed;
      candidates = buildPhraseCandidates(ocrWords, targetTokens);
    }
  }
  if (candidates.length === 0) {
    return { snapped: false, reason: "no_exact_ocr_match", box: null, match_count: 0 };
  }
  if (candidates.length === 1) {
    return {
      snapped: true,
      reason: candidates[0].match_kind,
      box: clampBox(candidates[0]),
      matched_text: candidates[0].text,
      match_count: 1,
    };
  }
  // Multiple exact matches: disambiguate using Gemma's rough hint box only as a tie-breaker.
  const hasValidHint =
    hintBox &&
    Number.isFinite(Number(hintBox.nx1)) &&
    Number.isFinite(Number(hintBox.ny1)) &&
    Number.isFinite(Number(hintBox.nx2)) &&
    Number.isFinite(Number(hintBox.ny2));
  if (!hasValidHint) {
    return {
      snapped: false,
      reason: "ambiguous_duplicate_no_hint",
      box: null,
      match_count: candidates.length,
    };
  }
  const ranked = candidates
    .map((c) => ({ cand: c, dist: centerDistance(c, hintBox) }))
    .sort((a, b) => a.dist - b.dist);
  if (Math.abs(ranked[1].dist - ranked[0].dist) < 0.03) {
    return {
      snapped: false,
      reason: "ambiguous_duplicate_tie",
      box: null,
      match_count: candidates.length,
    };
  }
  return {
    snapped: true,
    reason: `${ranked[0].cand.match_kind}_disambiguated`,
    box: clampBox(ranked[0].cand),
    matched_text: ranked[0].cand.text,
    match_count: candidates.length,
  };
}

module.exports = {
  MAX_OCR_CACHE_ENTRIES,
  normalizeToken,
  tokenizePhrase,
  getCachedOcrWords,
  setCachedOcrWords,
  clearOcrCache,
  snapLabelToOcrWords,
};
