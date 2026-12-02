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