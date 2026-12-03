import { describe, expect, it } from "vitest";
import { batchProgress, validateCsvFile } from "./batch";
import { makeBatch } from "../test/fixtures";

describe("validateCsvFile", () => {
  it("checks presence, extension, emptiness and size", () => {
    expect(validateCsvFile(null)).toMatch(/choose/i);
    expect(validateCsvFile(new File(["a"], "notes.txt"))).toMatch(/\.csv/);
    expect(validateCsvFile(new File([], "a.csv"))).toMatch(/empty/i);
    expect(validateCsvFile({ name: "a.csv", size: 2_000_000 } as File)).toMatch(/too large/i);
    expect(validateCsvFile(new File(["source,raw_text"], "A.CSV"))).toBeNull();
  });
});

describe("batchProgress", () => {
  it("counts rows that are not in flight as finished", () => {
    expect(batchProgress(makeBatch())).toEqual({ finished: 2, total: 3, percent: 67 });
  });
});