import { createMemoryStatusEmitter, type SessionStatusDoc } from "@/api/statusListener";

// Reuse the subscription utility until its definition moves here with mock removal.
export const statusSource = createMemoryStatusEmitter();

export function statusDoc(overrides: Partial<SessionStatusDoc> = {}): SessionStatusDoc {
  return {
    uid: "u1",
    state: "created",
    step: null,
    progress: 0,
    error_code: null,
    latest_report_version: null,
    updated_at: "2026-01-01T00:00:00.000Z",
    transcript_ready: false,
    speaker_confirmed: false,
    rating_submitted: false,
    has_rating: false,
    ...overrides,
  };
}
