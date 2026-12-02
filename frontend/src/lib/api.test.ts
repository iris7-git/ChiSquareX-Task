import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, describeError } from "./api";

function mockFetch(res: (...args: Parameters<typeof fetch>) => Promise<Response>) {
  const f = vi.fn(res);
  vi.stubGlobal("fetch", f);
  return f;
}
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("builds the list query string", async () => {
    const f = mockFetch(async () => json({ items: [], next_cursor: null, counts: {} }));
    await api.listLeads({ status: "NEEDS_REVIEW", cursor: "abc" });
    const url = String(f.mock.calls[0]?.[0]);
    expect(url).toContain("/api/leads?");
    expect(url).toContain("status=NEEDS_REVIEW");
    expect(url).toContain("limit=25");
    expect(url).toContain("cursor=abc");
  });

  it("maps a 400 JSON error to ApiError with details", async () => {
    mockFetch(async () =>
      json({ error: "invalid_request", message: "Request validation failed",
             details: [{ field: "raw_text", message: "must not be empty" }] }, 400));
    await expect(api.getLead("x")).rejects.toMatchObject({
      status: 400, code: "invalid_request", details: [{ field: "raw_text", message: "must not be empty" }],
    });
  });

  it("handles non-JSON error bodies (e.g. a proxy 502)", async () => {
    mockFetch(async () => new Response("<html>bad gateway</html>", { status: 502 }));
    await expect(api.getLead("x")).rejects.toMatchObject({ status: 502, code: "http_error" });
  });

  it("maps network failures to a friendly ApiError", async () => {
    mockFetch(async () => { throw new TypeError("Failed to fetch"); });
    await expect(api.getLead("x")).rejects.toMatchObject({ status: 0, code: "network" });
  });

  it("returns the health body even on 503", async () => {
    mockFetch(async () => json({ status: "degraded", db: "error", version: "0.1.0" }, 503));
    await expect(api.health()).resolves.toMatchObject({ status: "degraded", db: "error" });
  });
});

describe("describeError", () => {
  it("joins field details, falls back to message, and handles unknowns", () => {
    expect(describeError(new ApiError(400, "invalid_request", "bad", [{ field: "raw_text", message: "empty" }])))
      .toBe("raw_text: empty");
    expect(describeError(new ApiError(500, "http_error", "Request failed (500)"))).toBe("Request failed (500)");
    expect(describeError("weird")).toBe("Something went wrong");
  });
});