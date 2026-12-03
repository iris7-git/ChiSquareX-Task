import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      editLead: vi.fn(), approveLead: vi.fn(), rejectLead: vi.fn(), rerunLead: vi.fn(),
      getSettings: vi.fn(),
    },
  };
});
import { ApiError, api } from "../lib/api";
import { makeLead } from "../test/fixtures";
import { ReviewPanel } from "./ReviewPanel";

function renderPanel(lead = makeLead()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ReviewPanel lead={lead} />
    </QueryClientProvider>,
  );
}
const name = () => screen.getByLabelText("Your name");
const btn = (re: RegExp) => screen.getByRole("button", { name: re });

describe("ReviewPanel", () => {
  beforeEach(() => {
    
    for (const fn of [api.editLead, api.approveLead, api.rejectLead, api.rerunLead, api.getSettings]) {
      vi.mocked(fn).mockReset();
    }
    vi.mocked(api.getSettings).mockResolvedValue({ webhook_url: "https://hooks.example.com/secret/path" });
  });

  it("disables decisions until a reviewer name is entered", async () => {
    renderPanel();
    expect(btn(/^approve$/i)).toBeDisabled();
    expect(btn(/^reject$/i)).toBeDisabled();
    await userEvent.type(name(), "Asha");
    expect(btn(/^approve$/i)).toBeEnabled();
    expect(btn(/^reject$/i)).toBeEnabled();
  });

  it("sends only changed keys when saving edits", async () => {
    vi.mocked(api.editLead).mockResolvedValue(makeLead());
    renderPanel();
    await userEvent.type(name(), "Asha");
    await userEvent.click(btn(/edit fields/i));
    await userEvent.clear(screen.getByLabelText("Company name"));
    await userEvent.type(screen.getByLabelText("Company name"), "Globex");
    await userEvent.click(btn(/save changes/i));
    expect(api.editLead).toHaveBeenCalledWith("lead-1", { reviewer: "Asha", company_name: "Globex" });
  });

  it("blocks approve and reject while edits are unsaved", async () => {
    renderPanel();
    await userEvent.type(name(), "Asha");
    await userEvent.click(btn(/edit fields/i));
    await userEvent.type(screen.getByLabelText("Budget"), "$5k");
    expect(btn(/^approve$/i)).toBeDisabled();
    expect(btn(/^reject$/i)).toBeDisabled();
    expect(screen.getByText(/save or discard/i)).toBeInTheDocument();
  });

  it("asks for confirmation naming only the host before approving", async () => {
    vi.mocked(api.approveLead).mockResolvedValue(makeLead({ status: "APPROVED" }));
    renderPanel();
    await userEvent.type(name(), "Asha");
    await userEvent.click(btn(/^approve$/i));
    expect(await screen.findByText(/send this lead to hooks\.example\.com\?/i)).toBeInTheDocument();
    expect(screen.queryByText(/secret/)).not.toBeInTheDocument();
    expect(api.approveLead).not.toHaveBeenCalled();
    await userEvent.click(btn(/confirm approve/i));
    expect(api.approveLead).toHaveBeenCalledWith("lead-1", { reviewer: "Asha" });
  });

  it("explains a 409 conflict", async () => {
    vi.mocked(api.rejectLead).mockRejectedValue(new ApiError(409, "not_reviewable", "Lead is not reviewable"));
    renderPanel();
    await userEvent.type(name(), "Asha");
    await userEvent.click(btn(/^reject$/i));
    expect(await screen.findByRole("alert")).toHaveTextContent(/changed by someone else/i);
  });
});