// In-memory fake kept on purpose: the Firestore client hangs under msw and a permission-denied listener
// breaks later renders; timer-driven hook tests also need a fake clock, which the emulator cannot give.
import type { SessionStatusDoc, StatusListener } from "@/api/statusListener";

export interface MemoryStatusEmitter extends StatusListener {
  emit(sessionId: string, doc: SessionStatusDoc): void;
  emitError(sessionId: string, err: Error): void;
  remove(sessionId: string): void;
  clear(): void;
}

interface Sub {
  onStatus: (doc: SessionStatusDoc | null) => void;
  onError: (err: Error) => void;
}

export function createMemoryStatusEmitter(opts: { reportMissing?: boolean } = {}): MemoryStatusEmitter {
  const docs = new Map<string, SessionStatusDoc>();
  const subs = new Map<string, Set<Sub>>();

  const forEach = (sid: string, fn: (s: Sub) => void) => {
    for (const s of [...(subs.get(sid) ?? [])]) fn(s);
  };

  return {
    subscribe(sessionId, onStatus, onError) {
      const sub: Sub = { onStatus, onError };
      let set = subs.get(sessionId);
      if (!set) subs.set(sessionId, (set = new Set()));
      set.add(sub);
      const current = docs.get(sessionId);
      if (current) onStatus({ ...current });
      // Like Firestore's onSnapshot, a missing doc reports `null` (the page then asks the API, which answers 404).
      else if (opts.reportMissing) onStatus(null);
      return () => {
        subs.get(sessionId)?.delete(sub);
      };
    },
    emit(sessionId, doc) {
      docs.set(sessionId, { ...doc });
      forEach(sessionId, (s) => s.onStatus({ ...doc }));
    },
    emitError(sessionId, err) {
      forEach(sessionId, (s) => s.onError(err));
    },
    remove(sessionId) {
      docs.delete(sessionId);
      forEach(sessionId, (s) => s.onStatus(null));
    },
    clear() {
      docs.clear();
      subs.clear();
    },
  };
}

export const statusSource = createMemoryStatusEmitter();

export function statusDoc(overrides: Partial<SessionStatusDoc> = {}): SessionStatusDoc {
  return {
    uid: "u1",
    state: "created",
    step: null,
    progress: 0,
    error_code: null,
    error_kind: null,
    retries_left: null,
    counted: null,
    latest_report_version: null,
    updated_at: "2026-01-01T00:00:00.000Z",
    started_at: null,
    stage_started_at: null,
    waited_ms: 0,
    audio_s: null,
    progress_next: null,
    stage_expected_s: null,
    transcript_ready: false,
    speaker_confirmed: false,
    rating_submitted: false,
    has_rating: false,
    ...overrides,
  };
}
