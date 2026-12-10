/**
 * Live interview controller: drives the relay socket and the audio engine, no UI.
 * Protocol: authenticate during the handshake. Binary PCM16 16 kHz up; `ready`, binary PCM16 24 kHz,
 * `ai_speaking`, `interrupted`, `warn`, `time_up`, `error` down. A close that is not 1000 or 44xx is a dropped
 * connection: the same URL is retried for `reconnectWindowMs`; the recorder is paused meanwhile and resumed on
 * every `ready`, so the recording holds only connected time (matches the relay clock and the server limit).
 */
import {
  INTERVIEW_END_WAIT_MS,
  INTERVIEW_RECONNECT_WINDOW_MS,
  INTERVIEW_RETRY_DELAY_MS,
  INTERVIEW_TOKEN_WAIT_MS,
} from "../../../constants";
import { LiveErrorCode } from "../../../api/errorCodes";
import type { AudioEngine } from "../audio/engine";
import { createRelaySocket } from "../relay/createRelaySocket";
import type { RelaySocket } from "../relay/createRelaySocket";

export type Phase = "idle" | "connecting" | "live" | "reconnecting" | "ended" | "error";

export interface LiveState {
  phase: Phase;
  maxS: number;
  warnS: number;
  warned: boolean;
  timeUp: boolean;
  aiSpeaking: boolean;
  /** A `LiveErrorCode`, or the relay's own code, or null. */
  errorCode: string | null;
}

export interface ControllerOptions {
  url: string;
  getToken: () => Promise<string | null>;
  engine: Pick<AudioEngine, "playPcm24k" | "flush" | "pauseRecording" | "resumeRecording">;
  /** Defaults to `createRelaySocket`. */
  createSocket?: (url: string, token: string) => RelaySocket;
  reconnectWindowMs?: number;
  retryDelayMs?: number;
  endWaitMs?: number;
  /** Fallbacks until the relay says `ready`. */
  limits?: { maxS: number; warnS: number };
}

export interface LiveController {
  getState(): LiveState;
  subscribe(fn: () => void): () => void;
  /** Seconds of interview time so far, ticking locally between relay messages. */
  elapsed(): number;
  start(): void;
  sendFrame(frame: ArrayBuffer): void;
  /** Ask the relay to end; resolves once the socket is closed (or at once when it is not connected). */
  requestEnd(): Promise<void>;
  dispose(): void;
}

const OPEN = 1;

interface RelayMessage {
  type: string;
  elapsed_s?: number;
  max_s?: number;
  warn_s?: number;
  on?: boolean;
  code?: string;
}

/** Accept only recognized relay events and discard malformed readiness, speaking, or error payloads. */
function readRelayMessage(data: string): RelayMessage | null {
  let msg: RelayMessage;
  try {
    msg = JSON.parse(data) as RelayMessage;
  } catch {
    return null;
  }
  switch (msg?.type) {
    case "ready":
      return [msg.elapsed_s, msg.max_s, msg.warn_s].every((n) => n === undefined || (Number.isFinite(n) && n >= 0)) ? msg : null;
    case "ai_speaking":
      return typeof msg.on === "boolean" ? msg : null;
    case "error":
      return msg.code === undefined || typeof msg.code === "string" ? msg : null;
    case "interrupted":
    case "warn":
    case "time_up":
      return msg;
    default:
      return null;
  }
}

/** Manage the relay connection, bounded reconnects, and the live state consumed by the interview page. */
export function createLiveController(opts: ControllerOptions): LiveController {
  const windowMs = opts.reconnectWindowMs ?? INTERVIEW_RECONNECT_WINDOW_MS;
  const retryMs = opts.retryDelayMs ?? INTERVIEW_RETRY_DELAY_MS;
  const endWaitMs = opts.endWaitMs ?? INTERVIEW_END_WAIT_MS;
  const makeSocket = opts.createSocket ?? createRelaySocket;

  let state: LiveState = {
    phase: "idle",
    maxS: opts.limits?.maxS ?? 600,
    warnS: opts.limits?.warnS ?? 480,
    warned: false,
    timeUp: false,
    aiSpeaking: false,
    errorCode: null,
  };
  const listeners = new Set<() => void>();
  let socket: RelaySocket | undefined;
  let relayReady = false;
  let ending = false;
  let disposed = false;
  let firstDropAt: number | null = null;
  let contentSeen = true; // false from `ready` until the first audio / ai_speaking frame
  let stopTokenWait: (() => void) | undefined;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let baseElapsed = 0;
  let baseAt = Date.now();
  const endWaiters: (() => void)[] = [];

  const set = (patch: Partial<LiveState>) => {
    state = { ...state, ...patch };
    listeners.forEach((l) => l());
  };
  const settleEnd = () => {
    endWaiters.splice(0).forEach((r) => r());
  };

  const terminal = (phase: "ended" | "error", errorCode: string | null = null) => {
    stopTokenWait?.();
    if (retryTimer) clearTimeout(retryTimer);
    retryTimer = undefined;
    set({ phase, errorCode, aiSpeaking: false });
    settleEnd();
  };

  const noteContent = () => {
    if (!contentSeen) {
      contentSeen = true;
      firstDropAt = null;
    }
  };

  const waitForToken = async (waitMs: number) => {
    let timeout: ReturnType<typeof setTimeout> | undefined;
    const deadline = new Promise<undefined>((resolve) => {
      stopTokenWait = () => resolve(undefined);
      timeout = setTimeout(stopTokenWait, waitMs);
    });
    try {
      return await Promise.race([deadline, opts.getToken()]);
    } finally {
      clearTimeout(timeout);
      stopTokenWait = undefined;
    }
  };

  const connect = async () => {
    if (disposed || ending) return;
    retryTimer = undefined;
    relayReady = false;
    const now = Date.now();
    const waitMs = firstDropAt === null
      ? INTERVIEW_TOKEN_WAIT_MS
      : Math.min(INTERVIEW_TOKEN_WAIT_MS, firstDropAt + windowMs - now);
    if (waitMs <= 0) return terminal("error", LiveErrorCode.CONNECTION_LOST);

    let s: RelaySocket;
    try {
      const token = await waitForToken(waitMs);
      if (disposed || ending) return;
      if (token === undefined || Date.now() >= now + waitMs) return dropped();
      if (!token) {
        terminal("error", LiveErrorCode.SIGNED_OUT);
        return;
      }
      s = makeSocket(opts.url, token);
    } catch {
      if (!disposed && !ending) dropped();
      return;
    }
    socket = s;
    s.onmessage = (ev) => {
      if (socket !== s) return;
      if (typeof ev.data !== "string") {
        noteContent();
        opts.engine.playPcm24k(ev.data as ArrayBuffer);
        return;
      }
      const msg = readRelayMessage(ev.data);
      if (!msg) {
        console.warn("Ignored an invalid interview relay message.");
        return;
      }
      switch (msg.type) {
        case "ready":
          relayReady = true;
          contentSeen = false; // the reconnect budget resets on content, not on `ready` alone
          opts.engine.resumeRecording(); // no-op unless paused (also after a first-connect drop)
          baseElapsed = msg.elapsed_s ?? 0;
          baseAt = Date.now();
          set({ phase: "live", maxS: msg.max_s ?? state.maxS, warnS: msg.warn_s ?? state.warnS, errorCode: null });
          break;
        case "ai_speaking":
          noteContent();
          set({ aiSpeaking: msg.on === true });
          break;
        case "interrupted":
          opts.engine.flush();
          break;
        case "warn":
          set({ warned: true });
          break;
        case "time_up":
          set({ timeUp: true });
          break;
        case "error":
          set({ errorCode: msg.code ?? LiveErrorCode.RELAY_ERROR });
          break;
      }
    };
    s.onclose = (ev) => {
      if (socket !== s || disposed) return;
      relayReady = false;
      socket = undefined;
      const code = ev.code;
      if (code === 1000 || ending) return terminal("ended");
      if (code >= 4400 && code <= 4499) {
        const known: Record<number, string> = { 4404: LiveErrorCode.NOT_FOUND, 4409: LiveErrorCode.NOT_LIVE };
        return terminal("error", known[code] ?? LiveErrorCode.RELAY_ERROR);
      }
      dropped();
    };
  };

  // dropped: retry the same URL; the recorder pauses (connected time only)
  const dropped = () => {
    relayReady = false;
    const now = Date.now();
    firstDropAt ??= now;
    const remainingMs = firstDropAt + windowMs - now;
    if (remainingMs <= 0) return terminal("error", LiveErrorCode.CONNECTION_LOST);
    opts.engine.pauseRecording();
    set({ phase: "reconnecting" });
    if (!disposed && !ending) retryTimer = setTimeout(() => void connect(), Math.min(retryMs, remainingMs));
  };

  return {
    getState: () => state,
    subscribe(fn) {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
    elapsed() {
      return Math.min(state.maxS, baseElapsed + (Date.now() - baseAt) / 1000);
    },
    start() {
      if (state.phase !== "idle") return;
      set({ phase: "connecting" });
      void connect();
    },
    sendFrame(frame) {
      if (relayReady && socket && socket.readyState === OPEN) socket.send(frame);
    },
    requestEnd() {
      if (ending && state.phase === "ended") return Promise.resolve();
      ending = true;
      if (retryTimer) clearTimeout(retryTimer);
      retryTimer = undefined;
      const s = socket;
      if (!s || !relayReady || s.readyState !== OPEN) {
        terminal("ended");
        return Promise.resolve();
      }
      return new Promise<void>((resolve) => {
        const t = setTimeout(() => terminal("ended"), endWaitMs);
        endWaiters.push(() => {
          clearTimeout(t);
          resolve();
        });
        s.send(JSON.stringify({ type: "end" }));
      });
    },
    dispose() {
      disposed = true;
      stopTokenWait?.();
      if (retryTimer) clearTimeout(retryTimer);
      const s = socket;
      socket = undefined;
      try {
        s?.close(1000);
      } catch {
        /* already closed */
      }
      settleEnd();
    },
  };
}
