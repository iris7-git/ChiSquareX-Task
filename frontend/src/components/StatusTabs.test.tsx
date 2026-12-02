import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { StatusTabs } from "./StatusTabs";

const counts = { ALL: 10, AUTO_QUALIFIED: 4, NEEDS_REVIEW: 3, APPROVED: 1, REJECTED: 2 };

describe("StatusTabs", () => {
  it("renders five tabs with counts and marks the active one", () => {
    render(<StatusTabs value="NEEDS_REVIEW" counts={counts} onChange={() => {}} />);
    expect(screen.getAllByRole("tab")).toHaveLength(5);
    expect(screen.getByRole("tab", { name: /needs review/i })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: /^all/i })).toHaveAttribute("aria-selected", "false");
    expect(screen.getByRole("tab", { name: /needs review/i })).toHaveTextContent("3");
  });

  it("calls onChange with the clicked status", async () => {
    const onChange = vi.fn();
    render(<StatusTabs value="ALL" counts={counts} onChange={onChange} />);
    await userEvent.click(screen.getByRole("tab", { name: /rejected/i }));
    expect(onChange).toHaveBeenCalledWith("REJECTED");
  });

  it("shows a placeholder while counts are loading", () => {
    render(<StatusTabs value="ALL" counts={undefined} onChange={() => {}} />);
    expect(screen.getByRole("tab", { name: /approved/i })).toHaveTextContent("–");
  });
});