import { describe, expect, it } from "vitest";
import { validateNote, validateReviewer } from "./validation";

describe("validateReviewer", () => {
  it("accepts a normal name and rejects blank, long and control chars", () => {
    expect(validateReviewer("  Asha ")).toBeNull();
    expect(validateReviewer("   ")).toMatch(/enter your name/i);
    expect(validateReviewer("a".repeat(61))).toMatch(/too long/i);
    expect(validateReviewer("bad\u0007name")).toMatch(/invalid/i);
  });
});
describe("validateNote", () => {
  it("caps at 500 characters", () => {
    expect(validateNote("a".repeat(500))).toBeNull();
    expect(validateNote("a".repeat(501))).toMatch(/too long/i);
  });
});