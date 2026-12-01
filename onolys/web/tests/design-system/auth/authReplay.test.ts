import { describe, expect, it, vi } from "vitest";
import { createAuthReplayFetch } from "../../../src/design-system/auth/authReplay";

const res = (status: number) => new Response("{}", { status });
function setup(statuses: number[]) {
  const base = vi.fn<(r: Request) => Promise<Response>>(async () => res(statuses.shift() ?? 200));
  const getToken = vi.fn(async (force?: boolean) => (force ? "fresh" : "old"));
  const onSessionExpired = vi.fn();
  const prepare = vi.fn((r: Request) => r.headers.set("X-Test", "1"));
  const f = createAuthReplayFetch({ send: base, getToken, onSessionExpired, prepare });
  const sent = (i: number) => base.mock.calls[i]![0];
  return { f, base, getToken, onSessionExpired, prepare, sent };
}
const post = () => new Request("https://x/v1/a", { method: "POST", body: '{"a":1}' });

describe("createAuthReplayFetch", () => {
  it("attaches the bearer token after prepare", async () => {
    const s = setup([200]);
    await s.f(post());
    expect(s.sent(0).headers.get("Authorization")).toBe("Bearer old");
    expect(s.sent(0).headers.get("X-Test")).toBe("1");
  });

  it("drops Authorization when signed out", async () => {
    const s = setup([200]);
    s.getToken.mockResolvedValueOnce(null as never);
    const r = post();
    r.headers.set("Authorization", "Bearer stale");
    await s.f(r);
    expect(s.sent(0).headers.get("Authorization")).toBeNull();
  });

  it("401 retries once with a forced refresh and a replayable body", async () => {
    const s = setup([401, 200]);
    const r = await s.f(post());
    expect(r.status).toBe(200);
    expect(s.getToken).toHaveBeenNthCalledWith(2, true);
    expect(s.sent(1).headers.get("Authorization")).toBe("Bearer fresh");
    expect(s.sent(1).headers.get("X-Test")).toBe("1");
    expect(await s.sent(1).text()).toBe('{"a":1}');
    expect(s.prepare).toHaveBeenCalledOnce();
    expect(s.onSessionExpired).not.toHaveBeenCalled();
  });

  it("a second 401 signals expiry once and does not retry again", async () => {
    const s = setup([401, 401]);
    const r = await s.f(post());
    expect(r.status).toBe(401);
    expect(s.base).toHaveBeenCalledTimes(2);
    expect(s.onSessionExpired).toHaveBeenCalledOnce();
  });
});
