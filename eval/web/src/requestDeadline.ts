import { SUBMISSION_START_TIMEOUT_MS } from './generated/metadata';

/** Bound an operation, propagate caller cancellation, and expose its absolute deadline when needed. */
export async function withRequestDeadline<T>(
  perform: (signal: AbortSignal, startBy: number) => Promise<T>,
  { signal: parent, timeoutMs = SUBMISSION_START_TIMEOUT_MS, timeoutReason }: {
    signal?: AbortSignal;
    timeoutMs?: number;
    timeoutReason?: () => Error;
  } = {},
): Promise<T> {
  const deadline = new AbortController();
  const signal = parent ? AbortSignal.any([parent, deadline.signal]) : deadline.signal;
  signal.throwIfAborted();
  const startBy = Date.now() + timeoutMs;
  const timer = setTimeout(() => deadline.abort(timeoutReason?.() ?? new DOMException('The request timed out. Please try again.', 'TimeoutError')), timeoutMs);
  let onAbort: () => void;
  const aborted = new Promise<never>((_resolve, reject) => {
    onAbort = () => reject(signal.reason);
    signal.addEventListener('abort', onAbort, { once: true });
  });
  try { return await Promise.race([perform(signal, startBy), aborted]); }
  finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', onAbort!);
  }
}
