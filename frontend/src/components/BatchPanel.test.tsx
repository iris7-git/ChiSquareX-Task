import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, api: { ...actual.api, getBatch: vi.fn() } };
});
import { ApiError, api } from "../lib/api";
import { makeBatch } from "../test/fixtures";
import { BatchPanel } from "./BatchPanel";

function renderPanel() {
  const onOpenLead = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <BatchPanel batchId="b-1" selectedLeadId={null} onOpenLead={onOpenLead} onClose={vi.fn()} />
    </QueryClientProvider>,
  );
  return onOpenLead;
}

describe("BatchPanel", () => {
  beforeEach(() => {
    vi.mocked(api.getBatch).mockReset();
  });

  it("shows progress, summary and per-row results", async () => {
    vi.mocked(api.getBatch).mockResolvedValue(makeBatch());
    renderPanel();
    expect(await screen.findByText(/2 of 3 rows finished/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "67");
    expect(screen.getByText(/1 invalid/)).toBeInTheDocument();
    expect(screen.getByText("Invalid")).toBeInTheDocument();
    expect(screen.getByText(/Input should be 'email'/)).toBeInTheDocument();
    expect(screen.getByText("Auto-Qualified", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText("Processing…")).toBeInTheDocument();
  });

  it("opens a lead from a row, but invalid rows are not clickable", async () => {
    vi.mocked(api.getBatch).mockResolvedValue(makeBatch());
    const onOpenLead = renderPanel();
    await userEvent.click(await screen.findByText("Invalid"));
    expect(onOpenLead).not.toHaveBeenCalled();
    await userEvent.click(screen.getByText("Processing…"));
    expect(onOpenLead).toHaveBeenCalledWith("lead-2");
  });

  it("explains a missing batch", async () => {
    vi.mocked(api.getBatch).mockRejectedValue(new ApiError(404, "not_found", "Batch not found"));
    renderPanel();
    expect(await screen.findByRole("alert")).toHaveTextContent(/batch not found/i);
  });
});