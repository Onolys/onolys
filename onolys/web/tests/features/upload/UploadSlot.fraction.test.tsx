import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionStatusDoc } from "@/api/statusListener";
import { UploadSlot } from "@/features/upload/UploadSlot";
import * as uploader from "@/features/upload/uploader";

vi.mock("@/api/useApiClient", () => ({ useApiClient: () => ({}) }));
vi.mock("@/api/useUploadLimits", () => ({ useUploadLimits: () => undefined }));

const doc = { state: "uploading" } as SessionStatusDoc;
afterEach(() => vi.restoreAllMocks());

describe("UploadSlot onFraction", () => {
  it("reports the byte fraction from the job, null with no job", () => {
    const onFraction = vi.fn();
    vi.spyOn(uploader, "subscribeRegistry").mockImplementation(() => () => undefined);
    const getJob = vi.spyOn(uploader, "getJob").mockReturnValue(undefined);
    const client = new QueryClient();
    const { rerender } = render(<UploadSlot sessionId="s1" doc={doc} onFraction={onFraction} />, {
      wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
    });
    expect(onFraction).toHaveBeenLastCalledWith(null);

    const state = { phase: "uploading", loaded: 25, total: 100, attempt: 0 };
    const job = {
      subscribe: () => () => undefined,
      getState: () => state,
      cancel: vi.fn(),
      retry: vi.fn(),
    };
    getJob.mockReturnValue(job as unknown as uploader.UploadJob);
    rerender(<UploadSlot sessionId="s1" doc={{ ...doc }} onFraction={onFraction} />);
    expect(onFraction).toHaveBeenLastCalledWith(0.25);
    expect(screen.queryByRole("progressbar", { name: "Upload progress" })).not.toBeInTheDocument();
  });
});
