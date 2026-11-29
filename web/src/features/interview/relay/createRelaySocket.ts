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

/** Open the voice relay with binary audio delivered as ArrayBuffers. */
export function createRelaySocket(url: string): RelaySocket {
  const socket = new WebSocket(url);
  socket.binaryType = "arraybuffer";
  return socket;
}
