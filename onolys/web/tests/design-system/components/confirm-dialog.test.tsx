import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog } from "@ds/components/confirm-dialog";

function Harness({ busy = false, onConfirm = () => {} }: { busy?: boolean; onConfirm?: () => void }) {
  const [open, setOpen] = useState(true);
  return (
    <ConfirmDialog
      open={open}
      busy={busy}
      title="Cancel this session?"
      description="Processing stops."
      confirmLabel="Cancel session"
      cancelLabel="Keep processing"
      confirmVariant="default"
      onConfirm={onConfirm}
      onCancel={() => setOpen(false)}
    />
  );
}

describe("ConfirmDialog", () => {
  it("renders its copy, focuses the cancel button first, and confirms", async () => {
    const onConfirm = vi.fn();
    render(<Harness onConfirm={onConfirm} />);
    expect(screen.getByRole("alertdialog", { name: "Cancel this session?" })).toBeInTheDocument();
    expect(screen.getByText("Processing stops.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Keep processing" })).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Cancel session" }));
    expect(onConfirm).toHaveBeenCalledOnce();
  });

  it("closes on Escape and on the cancel button when idle", async () => {
    const { unmount } = render(<Harness />);
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    unmount();
    render(<Harness />);
    await userEvent.click(screen.getByRole("button", { name: "Keep processing" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
  });

  it("blocks Escape and Cancel while a request is in flight", async () => {
    render(<Harness busy />);
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Keep processing" })).toBeDisabled();
    const confirm = screen.getByRole("button", { name: "Cancel session" });
    expect(confirm).toBeDisabled();
    expect(confirm).toHaveAttribute("aria-busy", "true");
    expect(confirm.querySelector('[data-slot="spinner"]')).toBeInTheDocument();
  });
});


it("restores the confirmation label and re-enables it after pending work stops", () => {
  const { rerender } = render(<Harness busy />);
  const confirm = screen.getByRole("button", { name: "Cancel session" });
  expect(confirm).toHaveClass("ui-button-pending");
  rerender(<Harness busy={false} />);
  expect(confirm).toBeEnabled();
  expect(confirm).not.toHaveAttribute("aria-busy");
  expect(confirm).not.toHaveClass("ui-button-pending");
  expect(confirm.querySelector('[data-slot="spinner"]')).not.toBeInTheDocument();
});
