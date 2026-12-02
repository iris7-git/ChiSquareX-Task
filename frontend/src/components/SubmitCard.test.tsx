import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, api: { ...actual.api, submitLead: vi.fn() } };
});
import { ApiError, api } from "../lib/api";
import { SubmitCard } from "./SubmitCard";

function renderCard() {
  const onSubmitted = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <SubmitCard onSubmitted={onSubmitted} />
    </QueryClientProvider>,
  );
  return onSubmitted;
}

const textarea = () => screen.getByLabelText(/lead text/i) as HTMLTextAreaElement;
const submit = () => screen.getByRole("button", { name: /submit lead/i });

describe("SubmitCard", () => {
  beforeEach(() => {vi.mocked(api.submitLead).mockReset()});

  it("fills text and source from a preset", async () => {
    renderCard();
    await userEvent.click(screen.getByRole("button", { name: /sample 2/i }));
    expect(textarea().value).toContain("doc.rahul99@gmail.com");
    expect(screen.getByLabelText(/source/i)).toHaveValue("dm");
  });

  it("blocks empty submissions without calling the API", async () => {
    renderCard();
    await userEvent.click(submit());
    expect(screen.getByRole("alert")).toHaveTextContent(/paste some lead text/i);
    expect(api.submitLead).not.toHaveBeenCalled();
  });

  it("blocks over-long text", async () => {
    renderCard();
    fireEvent.change(textarea(), { target: { value: "a".repeat(10_001) } });
    await userEvent.click(submit());
    expect(screen.getByRole("alert")).toHaveTextContent(/too long/i);
    expect(api.submitLead).not.toHaveBeenCalled();
  });

  it("submits trimmed text, reports the result and opens the lead", async () => {
    vi.mocked(api.submitLead).mockResolvedValue({
      lead_id: "id-1", duplicate: false, pipeline_state: "DONE", status: "NEEDS_REVIEW",
      message: "Lead processed.", extracted: null, enrichment: null,
      routing_reason: "Needs review: No contact email was found in the message.",
    });
    const onSubmitted = renderCard();
    await userEvent.type(textarea(), "  hello there  ");
    await userEvent.click(submit());
    expect(api.submitLead).toHaveBeenCalledWith({ source: "email", raw_text: "hello there" });
    expect(await screen.findByRole("status")).toHaveTextContent(/needs review/i);
    expect(onSubmitted).toHaveBeenCalledWith("id-1");
  });

  it("shows server validation errors", async () => {
    vi.mocked(api.submitLead).mockRejectedValue(
      new ApiError(400, "invalid_request", "Request validation failed", [{ field: "raw_text", message: "must not be empty" }]),
    );
    renderCard();
    await userEvent.type(textarea(), "x");
    await userEvent.click(submit());
    expect(await screen.findByRole("alert")).toHaveTextContent("raw_text: must not be empty");
  });
});