import { VOICE_RELAY_FIREBASE_PROTOCOL_PREFIX, VOICE_RELAY_SUBPROTOCOL } from "../../../constants";

type Handler = ((ev: Event) => void) | null;

/** The slice of `WebSocket` the interview feature uses; a real `WebSocket` satisfies it. */
export interface RelaySocket extends EventTarget {
  readonly readyState: number;
  binaryType: BinaryType;
  onopen: Handler;
  onmessage: ((ev: MessageEvent) => void) | null;
  onclose: ((ev: CloseEvent) => void) | null;
  onerror: Handler;
  send(data: string | ArrayBuffer | Int16Array<ArrayBuffer>): void;
  close(code?: number, reason?: string): void;
}

/** Offer the credential during the relay handshake and receive binary audio as ArrayBuffers. */
export function createRelaySocket(url: string, token: string): RelaySocket {
  const socket = new WebSocket(url, [VOICE_RELAY_SUBPROTOCOL, VOICE_RELAY_FIREBASE_PROTOCOL_PREFIX + token]);
  socket.binaryType = "arraybuffer";
  return socket;
}
