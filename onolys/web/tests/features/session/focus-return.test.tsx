import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { CancelLink } from "@/features/session/CancelLink";
import { DeleteSession } from "@/features/session/DeleteSession";

vi.mock("@/api/useApiClient", () => ({ useApiClient: () => ({}) }));

function deleteSession() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <DeleteSession id="s_abc123" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("button", { name: "Delete session" });
}

describe("focus returns to the opening button when a controlled dialog closes", () => {
  for (const [how, close] of [
    ["Escape", () => userEvent.keyboard("{Escape}")],
    ["Cancel", () => userEvent.click(screen.getByRole("button", { name: "Cancel" }))],
  ] as const) {
    it(`DeleteSession after ${how}`, async () => {
      const opener = deleteSession();
      await userEvent.click(opener);
      expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
      await close();
      await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
      await waitFor(() => expect(opener).toHaveFocus());
    });
  }

  for (const [how, close] of [
    ["Escape", () => userEvent.keyboard("{Escape}")],
    ["Keep processing", () => userEvent.click(screen.getByRole("button", { name: "Keep processing" }))],
  ] as const) {
    it(`CancelLink after ${how}`, async () => {
      render(<CancelLink state="running" pending={false} onConfirm={() => {}} />);
      const opener = screen.getByRole("button", { name: "Cancel session" });
      await userEvent.click(opener);
      expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
      await close();
      await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
      await waitFor(() => expect(opener).toHaveFocus());
    });
  }
});
