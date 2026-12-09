import { http, HttpResponse } from "msw";
import { apiBaseUrl } from "@/api/client";
import type { components } from "@/api/schema";

type Schemas = components["schemas"];
const AT = "2026-01-01T00:00:00.000Z";

export function sessionDetail(overrides: Partial<Schemas["SessionDetail"]> = {}): Schemas["SessionDetail"] {
  return {
    id: "s1", status: "created", created_at: AT, updated_at: AT,
    language: "auto", n_runs: 1, progress: 0, links: {}, warnings: [],
    flags: { transcript_ready: false, speaker_confirmed: false, rating_submitted: false, has_rating: false },
    ...overrides,
  };
}

/** Supply the canonical sample report explicitly when a test needs report content. */
export function reportView(overrides: Partial<Schemas["ReportView"]> = {}): Schemas["ReportView"] {
  return { report_id: "report1", run_id: "r1", version: 1, report_schema_version: "0.0.1", created_at: AT, report: {}, ...overrides };
}

export function uploadLimits(overrides: Partial<Schemas["UploadLimits"]> = {}): Schemas["UploadLimits"] {
  return {
    max_bytes: 1024 * 1024, max_duration_s: 60, interview_max_duration_s: 60,
    short_warning_s: 10, transcript_max_bytes: 1024 * 1024, transcript_min_words: 50,
    session_title_max_chars: 200, coded_max_duration_s: 25 * 60, coded_max_words: 6000, extensions: ["mp3"], mime_types: ["audio/mpeg"],
    ...overrides,
  };
}

export function usage(overrides: Partial<Schemas["Usage"]> = {}): Schemas["Usage"] {
  return { eval: { month: { used: 1, cap: 20, resets_at: AT } }, interview: { month: { used: 0, cap: 5, resets_at: AT } }, ...overrides };
}

export function me(flags: Partial<Schemas["MeFlags"]> = {}): Schemas["Me"] {
  return { flags: { ai_interview: true, app_access: true, coding_miti: true, ...flags } };
}

type ResponseOptions = { baseUrl?: string; once?: boolean };
const url = (path: string, options: ResponseOptions) => `${(options.baseUrl ?? apiBaseUrl()).replace(/\/$/, "")}${path}`;

/** Exact API routes; no authentication, transitions, or server-side state. */
export const respond = {
  usage(body: Schemas["Usage"], options: ResponseOptions = {}) {
    return http.get(url("/usage", options), () => HttpResponse.json(body), { once: options.once });
  },
  me(body: Schemas["Me"], options: ResponseOptions = {}) {
    return http.get(url("/me", options), () => HttpResponse.json(body), { once: options.once });
  },
  sessionDetail(id: string, body: Schemas["SessionDetail"], options: ResponseOptions = {}) {
    return http.get(url(`/sessions/${encodeURIComponent(id)}`, options), () => HttpResponse.json(body), { once: options.once });
  },
  reportView(id: string, version: number, body: Schemas["ReportView"], options: ResponseOptions = {}) {
    return http.get(url(`/sessions/${encodeURIComponent(id)}/reports/${version}`, options), () => HttpResponse.json(body), { once: options.once });
  },
  uploadLimits(body: Schemas["UploadLimits"], options: ResponseOptions = {}) {
    return http.get(url("/upload-limits", options), () => HttpResponse.json(body), { once: options.once });
  },
};
