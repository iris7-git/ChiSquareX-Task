import { describe, expect, it } from "vitest";
import { dedupeById, formatConfidence, isInFlight, statusLabel } from "./format";
import { validateRawText } from "./validation";

describe("format helpers", () => {
  it("maps every status to its tab label", () => {
    expect(statusLabel("ALL")).toBe("All");
    expect(statusLabel("AUTO_QUALIFIED")).toBe("Auto-Qualified");
    expect(statusLabel("NEEDS_REVIEW")).toBe("Needs Review");
  });
  it("formats confidence as a percentage and handles null", () => {
    expect(formatConfidence(0.9)).toBe("90%");
    expect(formatConfidence(0)).toBe("0%");
    expect(formatConfidence(1)).toBe("100%");
    expect(formatConfidence(null)).toBe("—");
  });
  it("detects in-flight pipeline states", () => {
    expect(isInFlight("QUEUED")).toBe(true);
    expect(isInFlight("PROCESSING")).toBe(true);
    expect(isInFlight("DONE")).toBe(false);
    expect(isInFlight("FAILED")).toBe(false);
  });
  it("dedupes by id keeping the first occurrence", () => {
    expect(dedupeById([{ id: "a", v: 1 }, { id: "b", v: 2 }, { id: "a", v: 3 }])).toEqual([
      { id: "a", v: 1 }, { id: "b", v: 2 },
    ]);
  });
});

describe("validateRawText", () => {
  it("rejects empty and whitespace-only text", () => {
    expect(validateRawText("")).not.toBeNull();
    expect(validateRawText("   \n ")).not.toBeNull();
  });
  it("rejects text over 10,000 characters", () => {
    expect(validateRawText("a".repeat(10_001))).toMatch(/too long/i);
  });
  it("accepts normal text and exactly 10,000 characters", () => {
    expect(validateRawText("hello")).toBeNull();
    expect(validateRawText("a".repeat(10_000))).toBeNull();
  });
});