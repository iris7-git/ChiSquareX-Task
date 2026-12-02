import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, api: { ...actual.api, health: vi.fn() } };
});
import { ApiError, api } from "../lib/api";
import { HealthBanner } from "./HealthBanner";

function renderBanner(maxRetries = 0) {
  const qc = new QueryClient();
  render(
    <QueryClientProvider client={qc}>
      <HealthBanner maxRetries={maxRetries} retryDelayMs={1} />
    </QueryClientProvider>,
  );
}

describe("HealthBanner", () => {
  beforeEach(() => {vi.mocked(api.health).mockReset()});

  it("shows the waking-up message while the first request is pending", () => {
    vi.mocked(api.health).mockReturnValue(new Promise(() => {}));
    renderBanner();
    expect(screen.getByRole("status")).toHaveTextContent(/connecting to backend/i);
    expect(screen.getByRole("status")).toHaveTextContent(/wake up/i);
  });

  it("shows an ok chip once healthy", async () => {
    vi.mocked(api.health).mockResolvedValue({ status: "ok", db: "ok", version: "0.1.0" });
    renderBanner();
    expect(await screen.findByText(/backend ok/i)).toBeInTheDocument();
  });

  it("shows a degraded notice when the DB is down", async () => {
    vi.mocked(api.health).mockResolvedValue({ status: "degraded", db: "error", version: "0.1.0" });
    renderBanner();
    expect(await screen.findByText(/degraded/i)).toBeInTheDocument();
  });

  it("shows unreachable after retries are exhausted", async () => {
    vi.mocked(api.health).mockRejectedValue(new ApiError(0, "network", "Cannot reach the server."));
    renderBanner(0);
    expect(await screen.findByText(/unreachable/i)).toBeInTheDocument();
  });
});