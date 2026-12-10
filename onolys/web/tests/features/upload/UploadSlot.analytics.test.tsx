import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/errors";
import { statusDoc } from "tests/helpers/statusSource";
import { track } from "@/app/analytics";
import { prepareUpload } from "@/features/upload/startUpload";
import { UploadSlot } from "@/features/upload/UploadSlot";
import * as uploader from "@/features/upload/uploader";
import type { UploadState } from "@/features/upload/uploader";

vi.mock("@/app/analytics", async (importOriginal) => ({ ...await importOriginal<object>(), track: vi.fn() }));
vi.mock("@/api/useApiClient", () => ({ useApiClient: () => ({}) }));
vi.mock("@/api/useUploadLimits", () => ({ useUploadLimits: () => undefined }));
vi.mock("@/features/upload/startUpload", () => ({ prepareUpload: vi.fn() }));
vi.mock("@/features/upload/useFilePick", () => ({
  useFilePick: () => ({ file: new File(["x"], "private-name.mp3"), check: null, checking: false, pick: vi.fn(), ready: true }),
}));

const doc = statusDoc({ state: "uploading", rating_submitted: true });

/** A job whose state becomes `after` once start or retry settles. */
function fakeJob(before: UploadState["phase"], after: Partial<UploadState>) {
  let state = { phase: before, loaded: 1, total: 4, attempt: 0 } as UploadState;
  const settle = vi.fn(async () => { state = { ...state, ...after } as UploadState; });
  return {
    job: { subscribe: () => () => undefined, getState: () => state, cancel: vi.fn(), retry: settle, start: settle },
    settle,
  };
}

function show() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><UploadSlot sessionId="private-session" doc={doc} /></QueryClientProvider>);
}

beforeEach(() => {
  vi.mocked(track).mockReset();
  vi.mocked(prepareUpload).mockReset();
  vi.spyOn(uploader, "subscribeRegistry").mockImplementation(() => () => undefined);
});
afterEach(() => vi.restoreAllMocks());

describe("upload analytics", () => {
  it("tracks a cancelled upload", async () => {
    const { job } = fakeJob("uploading", {});
    vi.spyOn(uploader, "getJob").mockReturnValue(job as unknown as uploader.UploadJob);
    show();
    await userEvent.click(screen.getByRole("button", { name: "Cancel upload" }));
    expect(job.cancel).toHaveBeenCalledOnce();
    expect(track).toHaveBeenCalledExactlyOnceWith("upload_cancel", { outcome: "success" });
  });

  it.each([
    [{ phase: "done" }, { outcome: "success" }],
    [{ phase: "failed", error: { code: "upload_network", message: "private" } }, { outcome: "error", reason: "network" }],
  ] as const)("tracks a retried upload once it settles as %o", async (after, params) => {
    const { job } = fakeJob("failed", after);
    vi.spyOn(uploader, "getJob").mockReturnValue(job as unknown as uploader.UploadJob);
    show();
    await userEvent.click(screen.getByRole("button", { name: "Retry upload" }));
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("upload_retry", params));
  });

  it("does not track a retry that the user cancelled", async () => {
    const { job, settle } = fakeJob("failed", { phase: "cancelled" });
    vi.spyOn(uploader, "getJob").mockReturnValue(job as unknown as uploader.UploadJob);
    show();
    await userEvent.click(screen.getByRole("button", { name: "Retry upload" }));
    await waitFor(() => expect(settle).toHaveBeenCalledOnce());
    expect(track).not.toHaveBeenCalled();
  });

  it("tracks a resumed upload once the restarted job finishes", async () => {
    const { job } = fakeJob("idle", { phase: "done" });
    const getJob = vi.spyOn(uploader, "getJob").mockReturnValue(undefined);
    vi.mocked(prepareUpload).mockImplementation(async () => { getJob.mockReturnValue(job as unknown as uploader.UploadJob); });
    show();
    await userEvent.click(screen.getByRole("button", { name: "Resume upload" }));
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("upload_retry", { outcome: "success" }));
  });

  it("tracks a resume that fails before the upload starts", async () => {
    vi.spyOn(uploader, "getJob").mockReturnValue(undefined);
    vi.mocked(prepareUpload).mockRejectedValue(new ApiError(409, "invalid_state", []));
    show();
    await userEvent.click(screen.getByRole("button", { name: "Resume upload" }));
    await waitFor(() => expect(track).toHaveBeenCalledExactlyOnceWith("upload_retry", { outcome: "error", reason: "invalid_state" }));
  });
});
