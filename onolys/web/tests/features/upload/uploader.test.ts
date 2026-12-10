import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/errors";
import { messageFor } from "@/api/errorCodes";
import {
  activeUploadCount,
  dropJob,
  getJob,
  registerJob,
  transferTimeoutMs,
  UploadJob,
  type UploadTarget,
  type UploadJobOptions,
} from "@/features/upload/uploader";

class FakeXhr {
  static all: FakeXhr[] = [];
  method = "";
  url = "";
  headers: Record<string, string> = {};
  body: unknown;
  status = 0;
  timeout = 0;
  aborted = false;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  upload: { onprogress: ((e: { lengthComputable: boolean; loaded: number; total: number }) => void) | null } = {
    onprogress: null,
  };
  constructor() {
    FakeXhr.all.push(this);
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader(k: string, v: string) {
    this.headers[k] = v;
  }
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  progress(loaded: number, total: number) {
    this.upload.onprogress?.({ lengthComputable: true, loaded, total });
  }
  finish(status: number) {
    this.status = status;
    this.onload?.();
  }
  fail() {
    this.onerror?.();
  }
}

const file = new Blob([new Uint8Array(1000)], { type: "audio/mpeg" });
const target = (n: number): UploadTarget => ({
  upload_url: `https://up.example/u${n}`,
  required_headers: { "Content-Type": "audio/mpeg", "x-goog-content-length-range": "0,314572800" },
});
const tick = () => new Promise((r) => setTimeout(r, 0));
const last = () => FakeXhr.all[FakeXhr.all.length - 1]!;

const noDelay = async () => undefined;

function make(opts: { first?: UploadTarget; fresh?: number; delay?: (ms: number) => Promise<void>; file?: Blob; onInitialOutcome?: UploadJobOptions["onInitialOutcome"] } = {}) {
  let n = opts.fresh ?? 1;
  const requestTarget = vi.fn(async () => target(++n));
  const complete = vi.fn(async () => undefined);
  const job = new UploadJob({
    file: opts.file ?? file,
    first: opts.first ?? target(1),
    delay: opts.delay ?? noDelay,
    requestTarget,
    complete,
    onInitialOutcome: opts.onInitialOutcome,
    createXhr: () => new FakeXhr() as unknown as XMLHttpRequest,
  });
  return { job, requestTarget, complete };
}

afterEach(() => {
  FakeXhr.all = [];
});

describe("UploadJob", () => {
  it("PUTs the file with exactly the required_headers and nothing else", async () => {
    const { job } = make();
    void job.start();
    await tick();
    const x = last();
    expect(x.method).toBe("PUT");
    expect(x.url).toBe("https://up.example/u1");
    expect(x.headers).toEqual(target(1).required_headers);
    expect(x.body).toBe(file);
  });

  it("reports progress, then completes and calls audio/complete once", async () => {
    const { job, complete } = make();
    void job.start();
    await tick();
    last().progress(250, 1000);
    expect(job.getState()).toMatchObject({ phase: "uploading", loaded: 250, total: 1000 });
    last().progress(1000, 1000);
    last().finish(200);
    await tick();
    expect(complete).toHaveBeenCalledTimes(1);
    expect(job.getState().phase).toBe("done");
  });

  it("cancel aborts the XHR, stops, and does not retry or complete", async () => {
    const { job, requestTarget, complete } = make();
    void job.start();
    await tick();
    job.cancel();
    await tick();
    expect(last().aborted).toBe(true);
    expect(job.getState().phase).toBe("cancelled");
    expect(FakeXhr.all).toHaveLength(1);
    expect(requestTarget).not.toHaveBeenCalled();
    expect(complete).not.toHaveBeenCalled();
  });

  it("retries with a fresh URL up to 2 times (3 PUTs), then fails", async () => {
    const { job, requestTarget, complete } = make();
    void job.start();
    await tick();
    last().finish(503);
    await tick();
    expect(FakeXhr.all).toHaveLength(2);
    expect(last().url).toBe("https://up.example/u2");
    last().fail();
    await tick();
    expect(FakeXhr.all).toHaveLength(3);
    expect(last().url).toBe("https://up.example/u3");
    expect(last().headers).toEqual(target(3).required_headers);
    last().finish(500);
    await tick();
    expect(FakeXhr.all).toHaveLength(3);
    expect(requestTarget).toHaveBeenCalledTimes(2);
    expect(job.getState()).toMatchObject({ phase: "failed", error: { code: "upload_unavailable" } });
    expect(complete).not.toHaveBeenCalled();
  });

  it.each(["X-Goog-Date=20181026T181309Z&X-Goog-Expires=900", "m=PUT&exp=1"])("replaces an expired signed target (%s)", async (query) => {
    const first = { ...target(1), upload_url: `https://up.example/u1?${query}` };
    const { job, requestTarget } = make({ first });
    const running = job.start();
    last().finish(403);
    await tick();
    expect(requestTarget).toHaveBeenCalledOnce();
    expect(last().url).toBe(target(2).upload_url);
    last().finish(200);
    await running;
    expect(job.getState().phase).toBe("done");
  });

  it.each([400, 403, 404, 413, 415])("does not retry storage rejection %i", async (status) => {
    const { job, requestTarget } = make();
    const running = job.start();
    last().finish(status);
    await running;
    expect(requestTarget).not.toHaveBeenCalled();
    expect(job.getState()).toMatchObject({ phase: "failed", error: { code: "upload_rejected" } });
  });

  it("keeps a safe typed error from target renewal and does not retry permanent rejections", async () => {
    const { job, requestTarget } = make();
    requestTarget.mockRejectedValueOnce(new ApiError(422, "unsupported_audio", [{ code: "unsupported_audio", message: "private data" }]));
    const running = job.start();
    last().fail();
    await running;
    expect(requestTarget).toHaveBeenCalledOnce();
    expect(job.getState()).toMatchObject({ phase: "failed", error: { code: "unsupported_audio", message: messageFor("unsupported_audio") } });
  });

  it("treats an aborted transfer as cancelled without replacing the target", async () => {
    const { job, requestTarget, complete } = make();
    const running = job.start();
    last().abort();
    await running;
    expect(requestTarget).not.toHaveBeenCalled();
    expect(complete).not.toHaveBeenCalled();
    expect(job.getState().phase).toBe("cancelled");
  });

  it("keeps the file for a restarted upload when a cancelled PUT had just resolved", async () => {
    const { job, complete } = make();
    const cancelled = job.start();
    last().finish(200);
    job.cancel();
    const restarted = job.retry();
    await cancelled;
    await tick();

    expect(job.holdsFile).toBe(true);
    expect(complete).not.toHaveBeenCalled();
    expect(last().body).toBe(file);
    last().finish(200);
    await restarted;
    expect(complete).toHaveBeenCalledOnce();
  });

  it("succeeds when the second try works", async () => {
    const { job, complete } = make();
    void job.start();
    await tick();
    last().fail();
    await tick();
    last().finish(200);
    await tick();
    expect(job.getState().phase).toBe("done");
    expect(complete).toHaveBeenCalledTimes(1);
  });

  it("manual retry after failure requests a fresh URL and starts again", async () => {
    const { job, requestTarget } = make();
    void job.start();
    for (let i = 0; i < 3; i++) {
      await tick();
      last().fail();
    }
    await tick();
    expect(job.getState().phase).toBe("failed");
    void job.retry();
    await tick();
    expect(requestTarget).toHaveBeenCalledTimes(3);
    expect(FakeXhr.all).toHaveLength(4);
    expect(job.getState().phase).toBe("uploading");
  });

  it("reports the initial transfer and completion once across automatic and manual retries", async () => {
    const onInitialOutcome = vi.fn();
    const { job, complete } = make({ onInitialOutcome });
    complete.mockRejectedValueOnce(new ApiError(429, "monthly_cap_reached", []));
    const first = job.start();
    last().fail();
    await tick();
    expect(onInitialOutcome).not.toHaveBeenCalled();
    last().finish(200);
    await first;

    expect(onInitialOutcome.mock.calls).toEqual([
      ["upload_transfer"],
      ["upload_complete", "monthly_cap_reached"],
    ]);
    await job.retry();
    expect(onInitialOutcome).toHaveBeenCalledTimes(2);
  });

  it("a failed audio/complete is retried without re-uploading", async () => {
    const { job, complete } = make();
    complete.mockRejectedValueOnce(new Error("boom"));
    void job.start();
    await tick();
    last().finish(200);
    await tick();
    expect(job.getState().phase).toBe("failed");
    void job.retry();
    await tick();
    expect(FakeXhr.all).toHaveLength(1);
    expect(complete).toHaveBeenCalledTimes(2);
    expect(job.getState().phase).toBe("done");
  });
});

describe("UploadJob hardening", () => {
  it("C13: automatic retries back off exponentially instead of firing back to back", async () => {
    const gates: Array<() => void> = [];
    const delay = vi.fn(() => new Promise<void>((r) => gates.push(r)));
    const { job } = make({ delay });
    void job.start();
    await tick();
    last().fail();
    await tick();
    expect(delay).toHaveBeenLastCalledWith(1000);
    expect(FakeXhr.all).toHaveLength(1); // still waiting
    gates[0]!();
    await tick();
    expect(FakeXhr.all).toHaveLength(2);
    last().fail();
    await tick();
    expect(delay).toHaveBeenLastCalledWith(2000);
    expect(FakeXhr.all).toHaveLength(2);
    gates[1]!();
    await tick();
    expect(FakeXhr.all).toHaveLength(3);
  });

  it("C13: cancel during the backoff never starts the next PUT", async () => {
    let gate: () => void = () => {};
    const delay = vi.fn(() => new Promise<void>((r) => (gate = r)));
    const { job } = make({ delay });
    void job.start();
    await tick();
    last().fail();
    await tick();
    job.cancel();
    gate();
    await tick();
    expect(FakeXhr.all).toHaveLength(1);
    expect(job.getState().phase).toBe("cancelled");
  });

  it("sets a transfer deadline that scales with the file size", async () => {
    expect(transferTimeoutMs(1000)).toBe(5 * 60_000);
    expect(transferTimeoutMs(300 * 1024 * 1024)).toBe(2_400_000);
    const { job } = make();
    void job.start();
    await tick();
    expect(last().timeout).toBe(5 * 60_000);
  });

  it("releases the File once the transfer is done, even when complete() fails", async () => {
    const { job, complete } = make();
    complete.mockRejectedValueOnce(new Error("boom"));
    expect(job.holdsFile).toBe(true);
    void job.start();
    await tick();
    last().finish(200);
    await tick();
    expect(job.getState().phase).toBe("failed");
    expect(job.holdsFile).toBe(false);
    void job.retry();
    await tick();
    expect(job.getState().phase).toBe("done");
  });

  it("a settled job is evicted once nothing observes it; dropJob removes any job", async () => {
    const { job } = make();
    registerJob("s-evict", job);
    const off = job.subscribe(() => undefined);
    void job.start();
    await tick();
    last().finish(200);
    await tick();
    expect(job.getState().phase).toBe("done");
    expect(getJob("s-evict")).toBe(job); // still observed
    off();
    await tick();
    expect(getJob("s-evict")).toBeUndefined();

    const unobserved = make().job;
    registerJob("s-drop", unobserved);
    dropJob("s-drop");
    expect(getJob("s-drop")).toBeUndefined();
  });

  it("registering a job sweeps finished jobs nobody observes", async () => {
    const { job } = make();
    registerJob("s-old", job);
    void job.start();
    await tick();
    last().finish(200);
    await tick();
    registerJob("s-new", make().job);
    expect(getJob("s-old")).toBeUndefined();
    dropJob("s-new");
  });

  it("C12: a complete() failure carries the mapped API error into the state", async () => {
    const { job, complete } = make();
    complete.mockRejectedValueOnce(new ApiError(409, "invalid_state", []));
    void job.start();
    await tick();
    last().finish(200);
    await tick();
    expect(job.getState()).toMatchObject({ phase: "failed", error: { code: "invalid_state", message: messageFor("invalid_state") } });
    void job.retry();
    await tick();
    expect(job.getState().error).toBeUndefined();
  });
});

describe("beforeunload guard", () => {
  it("blocks unload only while an upload is active", async () => {
    const { job } = make();
    registerJob("s1", job);
    const idle = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(idle);
    expect(idle.defaultPrevented).toBe(false);
    expect(getJob("s1")).toBe(job);

    void job.start();
    await tick();
    expect(activeUploadCount()).toBe(1);
    const busy = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(busy);
    expect(busy.defaultPrevented).toBe(true);

    last().finish(200);
    await tick();
    const after = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(after);
    expect(after.defaultPrevented).toBe(false);
  });
});
