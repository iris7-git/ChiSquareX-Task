import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, api: { ...actual.api, uploadBatch: vi.fn() } };
});
import { ApiError, api } from "../lib/api";
import { makeBatch } from "../test/fixtures";
import { CsvUploadCard } from "./CsvUploadCard";

const user = userEvent.setup({ applyAccept: false }); // let the .txt case reach our own check

function renderCard() {
  const onUploaded = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <CsvUploadCard onUploaded={onUploaded} />
    </QueryClientProvider>,
  );
  return onUploaded;
}
const input = () => screen.getByLabelText(/csv file/i);
const submit = () => screen.getByRole("button", { name: /upload csv/i });

describe("CsvUploadCard", () => {
  beforeEach(() => {
    vi.mocked(api.uploadBatch).mockReset();
  });

  it("requires a file", async () => {
    renderCard();
    await user.click(submit());
    expect(screen.getByRole("alert")).toHaveTextContent(/choose a \.csv file/i);
    expect(api.uploadBatch).not.toHaveBeenCalled();
  });

  it("rejects a non-csv file without calling the API", async () => {
    renderCard();
    await user.upload(input(), new File(["hi"], "notes.txt", { type: "text/plain" }));
    await user.click(submit());
    expect(screen.getByRole("alert")).toHaveTextContent(/\.csv extension/i);
    expect(api.uploadBatch).not.toHaveBeenCalled();
  });

  it("uploads, reports the batch and hands over its id", async () => {
    vi.mocked(api.uploadBatch).mockResolvedValue(makeBatch({ warnings: ["Ignored unknown column(s): Notes"] }));
    const onUploaded = renderCard();
    const file = new File(["source,raw_text\nemail,hi"], "leads.csv", { type: "text/csv" });
    await user.upload(input(), file);
    await user.click(submit());
    expect(api.uploadBatch).toHaveBeenCalledWith(file);
    expect(await screen.findByRole("status")).toHaveTextContent(/3 rows \(1 invalid, 0 duplicate\)/i);
    expect(screen.getByRole("status")).toHaveTextContent(/ignored unknown column/i);
    await waitFor(() => expect(onUploaded).toHaveBeenCalledWith("b-1"));
  });

  it("shows server rejection details", async () => {
    vi.mocked(api.uploadBatch).mockRejectedValue(
      new ApiError(400, "invalid_csv", "CSV rejected", [
        { field: "file", message: "Missing required column(s): raw_text." },
      ]),
    );
    renderCard();
    await user.upload(input(), new File(["a,b"], "bad.csv", { type: "text/csv" }));
    await user.click(submit());
    expect(await screen.findByRole("alert")).toHaveTextContent("file: Missing required column(s): raw_text.");
  });
});