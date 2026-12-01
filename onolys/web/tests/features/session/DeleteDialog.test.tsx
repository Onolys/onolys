import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DeleteDialog } from "@/features/session/DeleteDialog";

describe("DeleteDialog", () => {
  it("keeps its copy, focus on Cancel, and confirm", async () => {
    const onConfirm = vi.fn();
    render(<DeleteDialog open busy={false} onConfirm={onConfirm} onCancel={() => {}} />);
    const dialog = screen.getByRole("alertdialog", { name: "Delete this session?" });
    expect(dialog).toHaveAttribute("data-slot", "delete-dialog");
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    expect(onConfirm).toHaveBeenCalledOnce();
  });

  it("does not call onCancel on Escape while busy", async () => {
    const onCancel = vi.fn();
    render(<DeleteDialog open busy onConfirm={() => {}} onCancel={onCancel} />);
    await userEvent.keyboard("{Escape}");
    expect(onCancel).not.toHaveBeenCalled();
  });
});
