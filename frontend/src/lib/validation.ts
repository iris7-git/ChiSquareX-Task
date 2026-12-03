export const MAX_RAW_TEXT = 10_000;

/** Mirrors the backend rule (non-empty after trimming, at most 10,000 chars). */
export function validateRawText(text: string): string | null {
  const t = text.trim();
  if (!t) return "Paste some lead text first.";
  if (t.length > MAX_RAW_TEXT) {
    return `Text is too long (${t.length.toLocaleString()} / ${MAX_RAW_TEXT.toLocaleString()} characters).`;
  }
  return null;
}

export const MAX_NOTE = 500;
export const MAX_REVIEWER = 60;

/** Mirrors the backend Reviewer type: trimmed, 1-60 chars, no control characters. */
export function validateReviewer(name: string): string | null {
  const t = name.trim();
  if (!t) return "Enter your name to review leads.";
  if (t.length > MAX_REVIEWER) return `Name is too long (max ${MAX_REVIEWER} characters).`;
  for (const ch of t) {
    const c = ch.charCodeAt(0);
    if (c < 0x20 || c === 0x7f) return "Name contains invalid characters.";
  }
  return null;
}

export function validateNote(note: string): string | null {
  return note.trim().length > MAX_NOTE ? `Note is too long (max ${MAX_NOTE} characters).` : null;
}