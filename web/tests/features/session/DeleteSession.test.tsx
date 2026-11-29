import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { DeleteSession } from "@/features/session/DeleteSession";

vi.mock("@/api/useApiClient", () => ({ useApiClient: () => ({}) }));

describe("DeleteSession", () => {
  it("renders the Delete session button with the destructive variant", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <DeleteSession id="s_abc123" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByRole("button", { name: "Delete session" })).toHaveAttribute("data-variant", "destructive");
  });
});
