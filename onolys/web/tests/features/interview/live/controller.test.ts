/** Controller reconnect rules: recorder resume on any `ready`; the reconnect budget resets on content only. */
import type { WebSocketHandlerConnection } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createLiveController } from "@/features/interview/live/controller";
import { server } from "../../../helpers/server";
import { socket } from "../../../helpers/socket";


const controllers: ReturnType<typeof createLiveController>[] = [];
function deferredToken() {
  let resolve!: (token: string) => void;
  const promise = new Promise<string>((complete) => { resolve = complete; });
  return { promise, resolve };
}

const ready = (resumed: boolean) => ({ type: "ready", resumed, elapsed_s: 0, max_s: 600, warn_s: 480 });

async function setup(getToken: () => Promise<string | null> = async () => "t", reconnectWindowMs = 5000) {
  const connections: {
    client: WebSocketHandlerConnection["client"];
    protocols: WebSocketHandlerConnection["info"]["protocols"];
    opened: ReturnType<typeof vi.fn>;
    messages: ReturnType<typeof vi.fn>;
  }[] = [];
  const relay = socket("ws://localhost/relay");
  server.use(relay.addEventListener("connection", ({ client, info }) => {
    const opened = vi.fn();
    const messages = vi.fn();
    client.addEventListener("open", opened);
    client.addEventListener("message", ({ data }) => messages(data));
    connections.push({ client, protocols: info.protocols, opened, messages });
  }));
  const engine = { playPcm24k: vi.fn(), flush: vi.fn(), pauseRecording: vi.fn(), resumeRecording: vi.fn() };
  const c = createLiveController({
    url: "ws://localhost/relay",
    getToken,
    engine,
    reconnectWindowMs,
    retryDelayMs: 1000,
  });
  controllers.push(c);
  const changed = vi.fn(() => c.getState().phase);
  c.subscribe(changed);
  c.start();
  // MSW delivers open/message/close in microtasks. Drain them without advancing the reconnect clock.
  await vi.advanceTimersByTimeAsync(0);
  return { c, connections, engine, changed };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(0);
});
afterEach(async () => {
  controllers.splice(0).forEach((controller) => controller.dispose());
  await vi.advanceTimersByTimeAsync(0);
  vi.useRealTimers();
});

describe("live controller reconnect", () => {
  it("reports malformed relay data without exposing it or blocking a valid message", async () => {
    const { c, connections } = await setup();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    try {
      const { client } = connections[0];
      client.send("{invalid data");
      client.send("null");
      client.send(JSON.stringify({ type: "ready", elapsed_s: "bad number" }));
      await vi.advanceTimersByTimeAsync(0);
      expect(warn.mock.calls).toEqual(Array.from({ length: 3 }, () => ["Ignored an invalid interview relay message."]));
      expect(c.getState().phase).toBe("connecting");
      client.send(JSON.stringify(ready(false)));
      await vi.advanceTimersByTimeAsync(0);
      expect(c.getState().phase).toBe("live");
    } finally {
      warn.mockRestore();
    }
  });

  it("resumes the recorder on a non-resumed ready after a first-connect drop", async () => {
    const getToken = vi.fn(async () => "second-token").mockResolvedValueOnce("first-token");
    const { c, connections, engine, changed } = await setup(getToken);
    expect(connections[0].protocols).toEqual(["onolys-voice", "firebase.first-token"]);
    connections[0].client.close(1006);
    await vi.advanceTimersByTimeAsync(0);
    expect(engine.pauseRecording).toHaveBeenCalledTimes(1);
    expect(c.getState().phase).toBe("reconnecting");
    await vi.advanceTimersByTimeAsync(999);
    expect(connections).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(connections).toHaveLength(2);
    expect(connections[1].opened).toHaveBeenCalledTimes(1);
    expect(connections[1].protocols).toEqual(["onolys-voice", "firebase.second-token"]);
    expect(connections[1].messages).not.toHaveBeenCalled();
    connections[1].client.send(JSON.stringify(ready(false)));
    await vi.advanceTimersByTimeAsync(0);
    expect(engine.resumeRecording).toHaveBeenCalledTimes(1);
    expect(c.getState().phase).toBe("live");
    expect(changed.mock.results.map(({ value }) => value)).toEqual(["connecting", "reconnecting", "live"]);
  });

  it("does not reset the reconnect budget on ready alone, only on content", async () => {
    const { c, connections, engine, changed } = await setup();
    connections[0].client.close(1006);
    await vi.advanceTimersByTimeAsync(0);
    // Upstream opens then fails right after ready: the original 5-second budget must expire exactly.
    for (let i = 1; i < 5; i++) {
      await vi.advanceTimersByTimeAsync(999);
      expect(connections).toHaveLength(i);
      expect(c.getState().phase).toBe("reconnecting");
      await vi.advanceTimersByTimeAsync(1);
      expect(connections).toHaveLength(i + 1);
      const { client, opened, messages } = connections[i];
      expect(opened).toHaveBeenCalledTimes(1);
      expect(messages).not.toHaveBeenCalled();
      client.send(JSON.stringify(ready(true)));
      await vi.advanceTimersByTimeAsync(0);
      expect(c.getState().phase).toBe("live");
      client.close(1006);
      await vi.advanceTimersByTimeAsync(0);
    }
    await vi.advanceTimersByTimeAsync(1000);
    expect(Date.now()).toBe(5000);
    expect(c.getState().phase).toBe("error");
    expect(c.getState().errorCode).toBe("connection_lost");
    expect(engine.pauseRecording).toHaveBeenCalledTimes(5);
    expect(engine.resumeRecording).toHaveBeenCalledTimes(4);
    expect(engine.playPcm24k).not.toHaveBeenCalled();
    expect(changed.mock.results.at(-1)?.value).toBe("error");
    await vi.advanceTimersByTimeAsync(1000);
    expect(connections).toHaveLength(5);
  });

  it("resets the budget once content arrives after ready", async () => {
    const { c, connections, engine, changed } = await setup();
    connections[0].client.close(1006);
    await vi.advanceTimersByTimeAsync(0);
    for (let i = 1; i <= 8; i++) {
      await vi.advanceTimersByTimeAsync(1000);
      expect(connections).toHaveLength(i + 1);
      const { client } = connections[i];
      client.send(JSON.stringify(ready(true)));
      await vi.advanceTimersByTimeAsync(0);
      expect(c.getState().phase).toBe("live");
      const audio = new ArrayBuffer(8);
      client.send(audio);
      await vi.advanceTimersByTimeAsync(0);
      expect(engine.playPcm24k).toHaveBeenLastCalledWith(audio);
      client.close(1006);
      await vi.advanceTimersByTimeAsync(0);
      expect(c.getState().phase).toBe("reconnecting");
    }
    expect(Date.now()).toBe(8000);
    expect(c.getState().phase).toBe("reconnecting");
    expect(c.getState().errorCode).toBeNull();
    expect(engine.playPcm24k).toHaveBeenCalledTimes(8);
    expect(engine.pauseRecording).toHaveBeenCalledTimes(9);
    expect(engine.resumeRecording).toHaveBeenCalledTimes(8);
    expect(changed.mock.results.some(({ value }) => value === "error")).toBe(false);
    for (const connection of connections) {
      expect(connection.messages).not.toHaveBeenCalled();
    }
  });
});

describe("live controller token failure", () => {
  it("pauses recording when initial token acquisition times out and ignores its late result", async () => {
    const pending = deferredToken();
    const getToken = vi.fn(async () => "retry-token").mockReturnValueOnce(pending.promise);
    const { c, connections, engine } = await setup(getToken);

    await vi.advanceTimersByTimeAsync(9999);
    expect(c.getState().phase).toBe("connecting");
    expect(connections).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(1);
    expect(c.getState().phase).toBe("reconnecting");
    expect(engine.pauseRecording).toHaveBeenCalledTimes(1);

    pending.resolve("late-initial-token");
    await vi.advanceTimersByTimeAsync(0);
    expect(connections).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(1000);
    expect(connections).toHaveLength(1);
    expect(connections[0].protocols).toEqual(["onolys-voice", "firebase.retry-token"]);
    connections[0].client.send(JSON.stringify(ready(false)));
    await vi.advanceTimersByTimeAsync(0);
    expect(c.getState().phase).toBe("live");
    expect(engine.resumeRecording).toHaveBeenCalledTimes(1);
  });

  it("denies a reconnect whose token arrives after the remaining reconnect window", async () => {
    const pending = deferredToken();
    const getToken = vi.fn(() => pending.promise).mockResolvedValueOnce("first-token");
    const { c, connections, engine } = await setup(getToken, 1500);
    connections[0].client.close(1006);
    await vi.advanceTimersByTimeAsync(1499);
    expect(getToken).toHaveBeenCalledTimes(2);
    expect(c.getState().phase).toBe("reconnecting");
    await vi.advanceTimersByTimeAsync(1);
    expect(c.getState()).toMatchObject({ phase: "error", errorCode: "connection_lost" });

    pending.resolve("late-reconnect-token");
    await vi.advanceTimersByTimeAsync(1000);
    expect(connections).toHaveLength(1);
    expect(getToken).toHaveBeenCalledTimes(2);
    expect(engine.resumeRecording).not.toHaveBeenCalled();
  });

  it("reports sign-out before opening a socket when no Firebase token exists", async () => {
    const { c, connections } = await setup(async () => null);
    expect(c.getState()).toMatchObject({ phase: "error", errorCode: "signed_out" });
    expect(connections).toHaveLength(0);
  });

  it("ends without opening a socket if the token resolves after End", async () => {
    const pending = deferredToken();
    const { c, connections } = await setup(() => pending.promise);
    await c.requestEnd();
    pending.resolve("late");
    await vi.advanceTimersByTimeAsync(10_001);
    expect(c.getState().phase).toBe("ended");
    expect(connections).toHaveLength(0);
  });

  it("retries a rejected token within the reconnect budget without opening a socket", async () => {
    const unhandled = vi.fn();
    process.on("unhandledRejection", unhandled);
    try {
      const getToken = vi.fn(() => Promise.reject(new Error("token")));
      const { c, connections, engine, changed } = await setup(getToken, 3000);
      expect(connections).toHaveLength(0);
      expect(c.getState().phase).toBe("reconnecting");
      for (let i = 1; i <= 3; i++) {
        await vi.advanceTimersByTimeAsync(999);
        expect(c.getState().phase).toBe("reconnecting");
        await vi.advanceTimersByTimeAsync(1);
        expect(connections).toHaveLength(0);
      }
      expect(Date.now()).toBe(3000);
      expect(c.getState().phase).toBe("error");
      expect(c.getState().errorCode).toBe("connection_lost");
      expect(getToken).toHaveBeenCalledTimes(3);
      expect(engine.pauseRecording).toHaveBeenCalledTimes(3);
      expect(engine.resumeRecording).not.toHaveBeenCalled();
      expect(changed.mock.results.map(({ value }) => value)).toEqual([
        "connecting", "reconnecting", "reconnecting", "reconnecting", "error",
      ]);
      await vi.advanceTimersByTimeAsync(1000);
      expect(connections).toHaveLength(0);
      expect(unhandled).not.toHaveBeenCalled();
    } finally {
      process.off("unhandledRejection", unhandled);
    }
  });

  it("dispose wins over a late token rejection", async () => {
    let rejectToken!: (error: Error) => void;
    const { c, connections, engine, changed } = await setup(() => new Promise<string | null>((_, reject) => (rejectToken = reject)));
    c.dispose();
    rejectToken(new Error("late"));
    await vi.advanceTimersByTimeAsync(10_001);
    expect(connections).toHaveLength(0);
    expect(c.getState().phase).toBe("connecting");
    expect(changed).toHaveBeenCalledTimes(1);
    expect(engine.pauseRecording).not.toHaveBeenCalled();
    expect(engine.resumeRecording).not.toHaveBeenCalled();
  });
});
