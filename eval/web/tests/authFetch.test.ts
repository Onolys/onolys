import { describe, expect, it, vi } from "vitest";
import { createAuthFetch } from "@/authFetch";
import { SUBMISSION_START_TIMEOUT_MS } from "@/generated/metadata";

const abortReason = new DOMException("User cancelled the read", "AbortError");

const res = (status: number) => new Response("{}", { status });
function setup(statuses: number[]) {
  const base = vi.fn(async (_r: Request) => res(statuses.shift() ?? 200));
  const getToken = vi.fn(async (force?: boolean): Promise<string | null> => (force ? "fresh" : "old"));
  const onUnauthorized = vi.fn();
  const onForbidden = vi.fn();
  const f = createAuthFetch({ fetch: base as unknown as typeof fetch, getToken, onUnauthorized, onForbidden });
  const auth = (i: number) => base.mock.calls[i]![0].headers.get("Authorization");
  return { f, base, getToken, onUnauthorized, onForbidden, auth };
}

describe("createAuthFetch", () => {
  it("attaches the bearer token and keeps other headers", async () => {
    const s = setup([200]);
    const r = await s.f("https://x/v1/audit", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    expect(r.status).toBe(200);
    expect(s.auth(0)).toBe("Bearer old");
    expect(s.base.mock.calls[0]![0].headers.get("Content-Type")).toBe("application/json");
    expect(s.getToken).toHaveBeenCalledWith(false);
  });

  it("sends no Authorization header when there is no token", async () => {
    const s = setup([200]);
    s.getToken.mockResolvedValueOnce(null);
    await s.f("https://x", {});
    expect(s.auth(0)).toBeNull();
  });

  it("401 forces exactly one refresh, retries with the fresh token, and succeeds", async () => {
    const s = setup([401, 200]);
    const r = await s.f("https://x", { method: "POST", body: "{}" });
    expect(r.status).toBe(200);
    expect(s.base).toHaveBeenCalledTimes(2);
    expect(s.getToken).toHaveBeenNthCalledWith(2, true);
    expect(s.auth(1)).toBe("Bearer fresh");
    expect(s.onUnauthorized).not.toHaveBeenCalled();
  });

  it("a second 401 does not refresh again and sends the user to login", async () => {
    const s = setup([401, 401]);
    const r = await s.f("https://x", {});
    expect(r.status).toBe(401);
    expect(s.base).toHaveBeenCalledTimes(2);
    expect(s.getToken).toHaveBeenCalledTimes(2);
    expect(s.onUnauthorized).toHaveBeenCalledOnce();
  });

  it("403 is reported once, not retried", async () => {
    const s = setup([403]);
    const r = await s.f("https://x", {});
    expect(r.status).toBe(403);
    expect(s.base).toHaveBeenCalledTimes(1);
    expect(s.onForbidden).toHaveBeenCalledOnce();
    expect(s.onUnauthorized).not.toHaveBeenCalled();
  });
});

describe('Eval request deadlines', () => {
  it('uses the same start deadline for both POST attempts and leaves reads unmarked', async () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date('2026-01-01T00:00:00Z'));
      const s = setup([401, 200, 200]);
      await s.f('https://x/v1/runs', { method: 'POST', body: '{}' });
      await s.f('https://x/v1/runs');
      const [first, second, read] = s.base.mock.calls.map(([request]) => request);
      expect(first.headers.get('X-Eval-Start-By')).toBe(String(Date.now() + SUBMISSION_START_TIMEOUT_MS));
      expect(second.headers.get('X-Eval-Start-By')).toBe(first.headers.get('X-Eval-Start-By'));
      expect(read.headers.has('X-Eval-Start-By')).toBe(false);
    } finally { vi.useRealTimers(); }
  });

  it('bounds a stalled token lookup and never sends an expired POST', async () => {
    vi.useFakeTimers();
    try {
      const s = setup([]);
      let receiveToken!: (token: string) => void;
      s.getToken.mockImplementation(() => new Promise(resolve => { receiveToken = resolve; }));
      const request = s.f('https://x/v1/runs', { method: 'POST' });
      const rejection = expect(request).rejects.toThrow(/timed out/i);
      await vi.advanceTimersByTimeAsync(SUBMISSION_START_TIMEOUT_MS);
      await rejection;
      receiveToken('late');
      await vi.advanceTimersByTimeAsync(0);
      expect(s.base).not.toHaveBeenCalled();
    } finally { vi.useRealTimers(); }
  });

  it('keeps the deadline while downloading the response body', async () => {
    vi.useFakeTimers();
    try {
      const s = setup([]);
      s.base.mockImplementation(async request => new Response(new ReadableStream({
        start(controller) {
          request.signal.addEventListener('abort', () => controller.error(request.signal.reason), { once: true });
        },
      })));
      const rejection = expect(s.f('https://x/v1/runs')).rejects.toThrow(/timed out/i);
      await vi.advanceTimersByTimeAsync(SUBMISSION_START_TIMEOUT_MS);
      await rejection;
    } finally { vi.useRealTimers(); }
  });

  it('aborts the fetch when a read times out, and preserves caller cancellation', async () => {
    vi.useFakeTimers();
    try {
      const s = setup([]);
      s.base.mockImplementation(() => new Promise(() => {}));
      const read = s.f('https://x/v1/runs');
      const timeout = expect(read).rejects.toThrow(/timed out/i);
      await vi.advanceTimersByTimeAsync(SUBMISSION_START_TIMEOUT_MS);
      await timeout;
      expect(s.base.mock.calls[0][0].signal.aborted).toBe(true);

      const controller = new AbortController();
      const caller = s.f(new Request('https://x/v1/runs', { signal: controller.signal }));
      const aborted = expect(caller).rejects.toBe(abortReason);
      controller.abort(abortReason);
      await aborted;
    } finally { vi.useRealTimers(); }
  });
});
