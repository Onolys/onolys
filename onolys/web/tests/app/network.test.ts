import { createServer } from "node:http";
import { once } from "node:events";
import { describe, expect, it, vi } from "vitest";
import { getStatusListener } from "@/api/statusListener";
import { server } from "tests/helpers/server";
import { respond, usage } from "tests/helpers/api";
import { statusDoc, statusSource } from "tests/helpers/statusSource";
import { socket } from "tests/helpers/socket";
import { createRelaySocket } from "@/features/interview/relay/createRelaySocket";

describe("network test seams", () => {
  it("rejects an unhandled request before it can reach the network", async () => {
    const received = vi.fn();
    const upstream = createServer((_request, response) => {
      received();
      response.end("unexpected outbound request");
    });
    upstream.listen(0, "127.0.0.1");
    await once(upstream, "listening");
    const address = upstream.address();
    if (!address || typeof address === "string") throw new Error("Missing loopback port");
    const diagnostic = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      await expect(fetch(`http://127.0.0.1:${address.port}/unhandled`)).rejects.toThrow();
      expect(received).not.toHaveBeenCalled();
      expect(diagnostic).toHaveBeenCalledWith(expect.stringContaining("unhandled"));
    } finally {
      diagnostic.mockRestore();
      await new Promise<void>((resolve, reject) => upstream.close((error) => error ? reject(error) : resolve()));
    }
  });

  it("serves an explicitly installed typed response", async () => {
    const body = usage();
    server.use(respond.usage(body, { baseUrl: "http://localhost/v1" }));
    expect(await (await fetch("http://localhost/v1/usage")).json()).toEqual(body);
  });

  it("pushes an exact status document through the registered listener", () => {
    const receive = vi.fn();
    const stop = getStatusListener().subscribe("s1", receive, vi.fn());
    const doc = statusDoc({ state: "running", progress: 65 });
    statusSource.emit("s1", doc);
    expect(receive).toHaveBeenCalledExactlyOnceWith(doc);
    stop();
  });

  it("intercepts a real WebSocket on the same server", async () => {
    const relay = socket("ws://localhost/relay");
    server.use(relay.addEventListener("connection", ({ client, info }) => {
      expect(info.protocols).toEqual(["onolys-voice", "firebase.fixture-token"]);
      expect(client.url.toString()).toBe("ws://localhost/relay");
      client.addEventListener("message", ({ data }) => client.send(data));
    }));
    const client = createRelaySocket("ws://localhost/relay", "fixture-token");
    expect(client.binaryType).toBe("arraybuffer");
    try {
      await new Promise<void>((resolve, reject) => {
        client.addEventListener("open", () => resolve(), { once: true });
        client.addEventListener("error", reject, { once: true });
      });
      const reply = new Promise<unknown>((resolve) => client.addEventListener("message", (event) => resolve((event as MessageEvent).data), { once: true }));
      client.send("hello");
      expect(await reply).toBe("hello");
    } finally {
      client.close();
    }
  });
});
