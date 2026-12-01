import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CopyButton } from "@ds/components/copy-button";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("CopyButton", () => {
  it("copies the value, then announces and shows the copied label", async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    render(<CopyButton value="abc" label="Copy ID" />);
    await user.click(screen.getByRole("button", { name: "Copy ID" }));
    expect(writeText).toHaveBeenCalledWith("abc");
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Copied to clipboard");
  });

  it.each([
    ["brief", "Copied", "Copy", ""],
    ["persistent", "Copied", "Copied", "Copied."],
    ["status", "Copy", "Copy", "Copied."],
  ] as const)("keeps %s feedback for its configured lifetime", async (feedback, label, finalLabel, announcement) => {
    userEvent.setup();
    vi.useFakeTimers();
    vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    render(<CopyButton value="abc" feedback={feedback} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Copy" })); });
    expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
    if (feedback === "status") expect(screen.getByRole("status")).toBeVisible();
    act(() => { vi.advanceTimersByTime(1500); });
    expect(screen.getByRole("button", { name: finalLabel })).toBeInTheDocument();
    expect(screen.getByRole("status").textContent).toBe(announcement);
  });

  it("shows a visible manual-copy message when the clipboard rejects", async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    render(<CopyButton value="abc" failureMessage="Select it to copy." />);
    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Select it to copy.");
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
  });
});
