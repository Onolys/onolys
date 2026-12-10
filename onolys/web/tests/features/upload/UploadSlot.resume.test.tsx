import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { statusDoc } from "tests/helpers/statusSource";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionStatusDoc } from "@/api/statusListener";
import { UploadSlot } from "@/features/upload/UploadSlot";
import * as uploader from "@/features/upload/uploader";

vi.mock("@/api/useApiClient", () => ({ useApiClient: () => ({}) }));
vi.mock("@/api/useUploadLimits", () => ({ useUploadLimits: () => undefined }));

afterEach(() => vi.restoreAllMocks());
function renderSlot(state: SessionStatusDoc["state"]) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <UploadSlot sessionId="s1" doc={statusDoc({ state, rating_submitted: true })} />
    </QueryClientProvider>,
  );
}

describe("UploadSlot resume (C4)", () => {
  it.each(["created", "uploading", "upload_incomplete"] as const)("%s with no job in this tab offers Resume", (state) => {
    vi.spyOn(uploader, "subscribeRegistry").mockImplementation(() => () => undefined);
    vi.spyOn(uploader, "getJob").mockReturnValue(undefined);
    renderSlot(state);
    expect(screen.getByRole("button", { name: "Resume upload" })).toBeInTheDocument();
    expect(screen.queryByText(/start a new session/i)).toBeNull();
  });

  it("a running job shows bytes without a second progress bar or Resume", () => {
    vi.spyOn(uploader, "subscribeRegistry").mockImplementation(() => () => undefined);
    const running = { phase: "uploading", loaded: 1, total: 4, attempt: 0 };
    const job = {
      subscribe: () => () => undefined,
      getState: () => running,
      cancel: vi.fn(),
      retry: vi.fn(),
    };
    vi.spyOn(uploader, "getJob").mockReturnValue(job as unknown as uploader.UploadJob);
    renderSlot("uploading");
    expect(screen.queryByRole("button", { name: "Resume upload" })).toBeNull();
    expect(screen.getByText(/MB \(25%\)/)).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("C12: a failed job shows the carried error message", () => {
    vi.spyOn(uploader, "subscribeRegistry").mockImplementation(() => () => undefined);
    const state = {
      phase: "failed",
      loaded: 4,
      total: 4,
      attempt: 0,
      error: { code: "invalid_state", message: "The specific upload failure was preserved." },
    };
    const job = { subscribe: () => () => undefined, getState: () => state, cancel: vi.fn(), retry: vi.fn() };
    vi.spyOn(uploader, "getJob").mockReturnValue(job as unknown as uploader.UploadJob);
    renderSlot("uploading");
    expect(screen.getByRole("alert")).toHaveTextContent("The specific upload failure was preserved.");
  });
});
