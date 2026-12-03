import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { parseSearch, useUrlState } from "./useUrlState";

const ID = "493673dc-e94c-40ca-981e-63013fdff799";

describe("parseSearch", () => {
  it("defaults to ALL with no lead", () => {
    expect(parseSearch("")).toEqual({ status: "ALL", lead: null, batch: null });
  });
  it("accepts a valid status and lead id", () => {
    expect(parseSearch(`?status=NEEDS_REVIEW&lead=${ID}`)).toEqual({ status: "NEEDS_REVIEW", lead: ID, batch: null });
  });
  it("ignores invalid values", () => {
    expect(parseSearch("?status=BOGUS&lead=not-a-uuid")).toEqual({ status: "ALL", lead: null, batch: null });
  });
});

describe("useUrlState", () => {
  beforeEach(() => window.history.replaceState(null, "", "/"));

  it("writes status and lead to the URL and removes them again", () => {
    const { result } = renderHook(() => useUrlState());
    expect(result.current[0]).toEqual({ status: "ALL", lead: null, batch: null });

    act(() => result.current[1]({ status: "NEEDS_REVIEW" }));
    expect(window.location.search).toBe("?status=NEEDS_REVIEW");
    expect(result.current[0].status).toBe("NEEDS_REVIEW");

    act(() => result.current[1]({ lead: ID }));
    expect(result.current[0]).toEqual({ status: "NEEDS_REVIEW", lead: ID, batch: null });

    act(() => result.current[1]({ status: "ALL", lead: null }));
    expect(window.location.search).toBe("");
    expect(result.current[0]).toEqual({ status: "ALL", lead: null, batch: null });
  });
});
