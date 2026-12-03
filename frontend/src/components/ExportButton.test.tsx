import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api } from "../lib/api";
import { ExportButton } from "./ExportButton";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, api: { ...actual.api, exportLeads: vi.fn() } };
});
const exportLeads = vi.mocked(api.exportLeads);

function setup() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ExportButton status="NEEDS_REVIEW" />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

describe("ExportButton", () => {
  beforeEach(() => {
    exportLeads.mockReset();
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:test");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("exports the active filter, downloads it and reports truncation", async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    exportLeads.mockResolvedValue({
      blob: new Blob(["a"]), filename: "x.csv", truncated: true, rows: 5000,
    });
    await setup().click(screen.getByRole("button", { name: /export csv/i }));
    await waitFor(() => expect(click).toHaveBeenCalledOnce());
    expect(exportLeads).toHaveBeenCalledWith("NEEDS_REVIEW");
    expect((await screen.findByRole("status")).textContent).toContain("5000");
  });

  it("shows an error", async () => {
    exportLeads.mockRejectedValue(new ApiError(500, "http_error", "Request failed (500)"));
    await setup().click(screen.getByRole("button", { name: /export csv/i }));
    expect((await screen.findByRole("alert")).textContent).toContain("500");
  });
});