import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    api: { ...actual.api, getSettings: vi.fn(), saveSettings: vi.fn(), testWebhook: vi.fn() },
  };
});
import { ApiError, api } from "../lib/api";
import { SettingsCard } from "./SettingsCard";

function renderCard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <SettingsCard />
    </QueryClientProvider>,
  );
}

describe("SettingsCard", () => {
  beforeEach(() => {
    vi.mocked(api.getSettings).mockReset();
    vi.mocked(api.saveSettings).mockReset();
    vi.mocked(api.testWebhook).mockReset();
  });

  it("opens by default when unconfigured and saves a trimmed URL with the server warning", async () => {
    vi.mocked(api.getSettings).mockResolvedValue({ webhook_url: null });
    vi.mocked(api.saveSettings).mockResolvedValue({ webhook_url: "https://webhook.site/abc", warning: "Saved, but unresolved." });
    renderCard();
    const input = await screen.findByLabelText("Webhook URL");
    await userEvent.type(input, " https://webhook.site/abc ");
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(api.saveSettings).toHaveBeenCalledWith("https://webhook.site/abc");
    expect(await screen.findByRole("status")).toHaveTextContent(/unresolved/i);
  });

  it("shows server validation errors", async () => {
    vi.mocked(api.getSettings).mockResolvedValue({ webhook_url: null });
    vi.mocked(api.saveSettings).mockRejectedValue(
      new ApiError(400, "invalid_request", "Webhook URL rejected", [{ field: "webhook_url", message: "That hostname is not allowed." }]),
    );
    renderCard();
    await userEvent.type(await screen.findByLabelText("Webhook URL"), "http://localhost/x");
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("webhook_url: That hostname is not allowed.");
  });

  it("is collapsed when configured, and shows the test result", async () => {
    vi.mocked(api.getSettings).mockResolvedValue({ webhook_url: "https://webhook.site/abc" });
    vi.mocked(api.testWebhook).mockResolvedValue({
      ok: true, status_code: 200, error_code: null, response_snippet: null, duration_ms: 120, target: "webhook.site",
    });
    renderCard();
    expect(await screen.findByText(/configured: webhook\.site/i)).toBeInTheDocument();
    expect(screen.queryByLabelText("Webhook URL")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /outbound webhook/i }));
    await userEvent.click(screen.getByRole("button", { name: /send test event/i }));
    expect(await screen.findByRole("status")).toHaveTextContent(/delivered to webhook\.site · HTTP 200/i);
  });
});