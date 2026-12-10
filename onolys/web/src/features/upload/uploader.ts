/**
 * App-level uploader. One PUT of the whole object with XMLHttpRequest, sending exactly
 * the API's `required_headers`. Temporary failures and expired targets retry with a fresh URL.
 * Jobs live in a module-level registry so they survive navigation to the session page.
 */
import { UPLOAD_MAX_AUTO_RETRIES, UPLOAD_MIN_BYTES_PER_S, UPLOAD_MIN_TRANSFER_MS, UPLOAD_RETRY_BACKOFF_MS } from "../../constants";
import { ApiError, describeError, type ErrorDescription } from "../../api/errors";
import { ClientErrorCode, messageFor } from "../../api/errorCodes";

export interface UploadTarget {
  upload_url: string;
  required_headers: Record<string, string>;
}

export type UploadPhase = "idle" | "uploading" | "completing" | "done" | "failed" | "cancelled";
type UploadStage = "upload_transfer" | "upload_complete";

export interface UploadState {
  phase: UploadPhase;
  loaded: number;
  total: number;
  /** 0 for the first PUT, 1 and 2 for the automatic retries. */
  attempt: number;
  /** Safe description of the last target, transfer, or completion failure. */
  error?: ErrorDescription;
}

export interface UploadJobOptions {
  file: Blob;
  /** The URL already issued by `POST …/audio`; later tries call `requestTarget`. */
  first?: UploadTarget;
  requestTarget: () => Promise<UploadTarget>;
  /** `POST …/audio/complete`. */
  complete: () => Promise<unknown>;
  /** Observe the settled stages of the first start, including any automatic transfer attempts. */
  onInitialOutcome?: (stage: UploadStage, errorCode?: string) => void;
  createXhr?: () => XMLHttpRequest;
  /** Wait between automatic retries (injectable for tests). */
  delay?: (ms: number) => Promise<void>;
}

/** Deadline for one PUT: generous (assumes a slow 128 KiB/s link), never under 5 minutes. */
export function transferTimeoutMs(bytes: number): number {
  return Math.max(UPLOAD_MIN_TRANSFER_MS, Math.ceil(bytes / UPLOAD_MIN_BYTES_PER_S) * 1000);
}

const /** Pause between automatic attempts so transient storage failures get time to clear. */ sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

type TransferCode = Exclude<ClientErrorCode, typeof ClientErrorCode.UNKNOWN>;

/** Carry a local upload failure code that determines the displayed message and retry behavior. */
class TransferError extends Error {
  constructor(readonly code: TransferCode) {
    super(messageFor(code));
  }
}

const /** Treat HTTP 408, 429, and server errors as recoverable transfer failures. */ transientStatus = (status: number) => status === 408 || status === 429 || (status >= 500 && status < 600);
const /** Recognize the browser's cancellation error so it can bypass automatic retries. */ isAbort = (error: unknown) =>
  typeof error === "object" && error !== null && "name" in error && error.name === "AbortError";

/** The local blob server and Cloud Storage both encode expiry in the signed URL. */
function targetExpired(query: URLSearchParams): boolean {
  const local = query.get("exp");
  if (query.get("m") === "PUT" && local && /^\d+$/.test(local)) return Date.now() > Number(local) * 1000;

  const signedAt = query.get("X-Goog-Date")?.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/);
  const seconds = query.get("X-Goog-Expires");
  if (!signedAt || !seconds || !/^\d+$/.test(seconds)) return false;
  const [, year, month, day, hour, minute, second] = signedAt;
  const expires = Date.parse(`${year}-${month}-${day}T${hour}:${minute}:${second}Z`) + Number(seconds) * 1000;
  return Date.now() > expires;
}

/** Turn failed storage responses into an expired target, timeout, unavailable service, or rejected transfer. */
function transferRejection(status: number, query: URLSearchParams): TransferError {
  if (status === 403 && targetExpired(query)) return new TransferError(ClientErrorCode.UPLOAD_TARGET_EXPIRED);
  if (status === 408) return new TransferError(ClientErrorCode.UPLOAD_TIMEOUT);
  return new TransferError(transientStatus(status) ? ClientErrorCode.UPLOAD_UNAVAILABLE : ClientErrorCode.UPLOAD_REJECTED);
}

/** Own the file, progress, and retry state until storage and session confirmation are complete. */
export class UploadJob {
  private state: UploadState;
  private listeners = new Set<() => void>();
  private xhr: XMLHttpRequest | null = null;
  private run = 0;
  private uploaded = false;
  private first: UploadTarget | undefined;
  private file: Blob | null;
  private readonly opts: Omit<UploadJobOptions, "file">;
  /** Set by the registry: told when the state or the observers change. */
  onChange?: () => void;

  constructor(options: UploadJobOptions) {
    const { file, ...opts } = options;
    this.opts = opts;
    this.file = file;
    this.first = opts.first;
    this.state = { phase: "idle", loaded: 0, total: file.size, attempt: 0 };
  }

  /** False once the transfer finished: the File is released, only `complete()` can still be retried. */
  get holdsFile(): boolean {
    return this.file !== null;
  }

  /** Finished (or never to run again) and nobody is watching it. */
  get evictable(): boolean {
    return this.state.phase === "done" && this.listeners.size === 0;
  }

  /** Read the current progress and phase snapshot used to render the upload slot. */
  getState = (): UploadState => this.state;

  /** Notify a listener on state changes and let the registry reconsider eviction on unsubscribe. */
  subscribe = (fn: () => void): (() => void) => {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
      this.onChange?.();
    };
  };

  get active(): boolean {
    return this.state.phase === "uploading" || this.state.phase === "completing";
  }

  /** Publish a fresh upload snapshot to both job subscribers and registry observers. */
  private set(patch: Partial<UploadState>) {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((l) => l());
    this.onChange?.();
  }

  /** Report stages of the first user start, leaving later retries to their own action. */
  private reportInitial(id: number, stage: UploadStage, errorCode?: string) {
    if (id !== 1) return;
    if (errorCode) this.opts.onInitialOutcome?.(stage, errorCode);
    else this.opts.onInitialOutcome?.(stage);
  }

  /** Start (or restart after failure/cancel) the upload. */
  start(): Promise<void> {
    if (this.active) return Promise.resolve();
    const id = ++this.run;
    if (this.uploaded) return this.finish(id);
    return this.upload(id);
  }

  /** Retry just the API confirmation if storage already has the bytes, or restart the transfer. */
  retry(): Promise<void> {
    return this.start();
  }

  /** Abort the active transfer and invalidate pending callbacks so they cannot overwrite cancellation. */
  cancel(): void {
    if (!this.active) return;
    this.run++;
    const xhr = this.xhr;
    this.xhr = null;
    xhr?.abort();
    this.set({ phase: "cancelled" });
  }

  /** Send the file with a fresh target on each retry, then release the file after storage accepts it. */
  private async upload(id: number): Promise<void> {
    this.set({ phase: "uploading", loaded: 0, attempt: 0, error: undefined });
    for (let attempt = 0; attempt <= UPLOAD_MAX_AUTO_RETRIES; attempt++) {
      try {
        const target = this.first ?? (await this.opts.requestTarget());
        if (id !== this.run) return;
        this.first = undefined; // once a target is used, a retry reserves a fresh one
        this.set({ attempt, loaded: 0 });
        if (id !== this.run) return;
        await this.put(target, id);
        if (id !== this.run) return;
        this.uploaded = true;
        this.file = null; // the bytes are stored: release the File (a retry only calls complete())
        break;
      } catch (e) {
        if (id !== this.run) return;
        if (isAbort(e)) {
          this.set({ phase: "cancelled" });
          return;
        }
        // Fetch rejects a target request with TypeError on transport failures.
        const err = e instanceof TypeError ? new TransferError(ClientErrorCode.UPLOAD_NETWORK) : e;
        const retry = err instanceof TransferError ? err.code !== ClientErrorCode.UPLOAD_REJECTED
          : err instanceof ApiError && transientStatus(err.status);
        if (!retry || attempt === UPLOAD_MAX_AUTO_RETRIES) {
          const error = err instanceof TransferError ? { code: err.code, message: err.message } : describeError(err);
          this.reportInitial(id, "upload_transfer", error.code);
          this.set({ phase: "failed", error });
          return;
        }
        await (this.opts.delay ?? sleep)(UPLOAD_RETRY_BACKOFF_MS * 2 ** attempt);
        if (id !== this.run) return;
      }
    }
    if (id !== this.run) return;
    this.reportInitial(id, "upload_transfer");
    return this.finish(id);
  }

  /** Confirm the stored file with the API and ignore the result if this attempt was cancelled or replaced. */
  private async finish(id: number): Promise<void> {
    this.set({ phase: "completing", loaded: this.state.total, error: undefined });
    try {
      await this.opts.complete();
      if (id !== this.run) return;
      this.reportInitial(id, "upload_complete");
      this.set({ phase: "done" });
    } catch (e) {
      if (id !== this.run) return;
      if (isAbort(e)) {
        this.set({ phase: "cancelled" });
        return;
      }
      const error = describeError(e);
      this.reportInitial(id, "upload_complete", error.code);
      this.set({ phase: "failed", error });
    }
  }

  /** Send the bytes to the signed URL with required headers and report progress for the current attempt. */
  private put(target: UploadTarget, id: number): Promise<void> {
    return new Promise((resolve, reject) => {
      const xhr = this.opts.createXhr ? this.opts.createXhr() : new XMLHttpRequest();
      this.xhr = xhr;
      const file = this.file;
      if (!file) return reject(new TransferError(ClientErrorCode.UPLOAD_REJECTED));
      let query: URLSearchParams;
      try {
        query = new URL(target.upload_url, window.location.href).searchParams;
        xhr.open("PUT", target.upload_url);
        xhr.timeout = transferTimeoutMs(file.size);
        for (const [k, v] of Object.entries(target.required_headers)) xhr.setRequestHeader(k, v);
      } catch {
        return reject(new TransferError(ClientErrorCode.UPLOAD_REJECTED));
      }
      xhr.upload.onprogress = (e) => {
        if (id === this.run && e.lengthComputable) this.set({ loaded: e.loaded, total: e.total });
      };
      xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(transferRejection(xhr.status, query)));
      xhr.onerror = () => reject(new TransferError(ClientErrorCode.UPLOAD_NETWORK));
      xhr.ontimeout = () => reject(new TransferError(ClientErrorCode.UPLOAD_TIMEOUT));
      xhr.onabort = () => reject(new DOMException("Upload aborted.", "AbortError"));
      try {
        xhr.send(file);
      } catch {
        reject(new TransferError(ClientErrorCode.UPLOAD_REJECTED));
      }
    });
  }
}

// ---- registry + unload guard ------------------------------------------------

const jobs = new Map<string, UploadJob>();
const registryListeners = new Set<() => void>();

/** Remove the job only if it is still the registered instance for the session. */
function evict(sessionId: string, job: UploadJob): void {
  if (jobs.get(sessionId) !== job) return;
  job.onChange = undefined;
  jobs.delete(sessionId);
  registryListeners.forEach((l) => l());
}

/** Cancel any previous job for the session and keep the replacement available across navigation. */
export function registerJob(sessionId: string, job: UploadJob): void {
  // Finished jobs nobody watches are dead weight (and may hold state): forget them first.
  jobs.forEach((j, id) => {
    if (id !== sessionId && j.evictable) evict(id, j);
  });
  jobs.get(sessionId)?.cancel();
  jobs.set(sessionId, job);
  // A finished job leaves the registry once its last observer is gone (a recheck, so a React
  // resubscribe in the same commit does not evict it).
  job.onChange = () => {
    if (job.evictable) setTimeout(() => job.evictable && evict(sessionId, job), 0);
  };
  registryListeners.forEach((l) => l());
}

/** Forget one session's job (session deleted, or no longer needed): cancels it if it still runs. */
export function dropJob(sessionId: string): void {
  const job = jobs.get(sessionId);
  if (!job) return;
  job.cancel();
  evict(sessionId, job);
}

/** Cancel every job and forget them (user changed: no File may outlive its owner). */
export function clearJobs(): void {
  jobs.forEach((j) => j.cancel());
  jobs.clear();
  registryListeners.forEach((l) => l());
}

/** Reconnect a mounted session view to the upload job already tracked for that ID. */
export function getJob(sessionId: string): UploadJob | undefined {
  return jobs.get(sessionId);
}

/** Notify a consumer when registry entries change and supply a function to unsubscribe. */
export function subscribeRegistry(fn: () => void): () => void {
  registryListeners.add(fn);
  return () => void registryListeners.delete(fn);
}

/** Count transfers and final confirmations still in flight for the navigation guard. */
export function activeUploadCount(): number {
  let n = 0;
  jobs.forEach((j) => {
    if (j.active) n++;
  });
  return n;
}

if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", (e) => {
    if (activeUploadCount() > 0) {
      e.preventDefault();
    }
  });
}
