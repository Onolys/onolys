export const CLICK_TARGETS = [
  "start_interview",
  "new_session",
  "upload_different",
  "interview_begin",
  "coded_transcript_open",
  "footer_privacy",
  "footer_terms",
  "footer_contact",
  "footer_sample",
  "theme_toggle",
] as const;

export const REASONS = [
  "invalid_credentials",
  "email_in_use",
  "weak_password",
  "popup_closed",
  "network",
  "upstream",
  "cap_reached",
  "invalid_file",
  "invalid_input",
  "invalid_state",
  "not_allowed",
  "browser_blocked",
  "other",
] as const;

const OUTCOMES = ["success", "error"] as const;

/** Approved event parameters and values. Page views get their separate URL fields from the router. */
export const EVENTS = {
  page_view: {},
  sign_up: { method: ["email"] },
  login: { method: ["email", "google"] },
  auth_error: {
    step: ["sign_up", "login", "google", "password_reset", "verification_email", "email_change"],
    reason: REASONS,
  },
  password_reset_requested: {},
  password_reset_completed: {},
  verification_email_sent: {},
  logout: {},
  email_verified: {},
  email_change_applied: {},
  ui_click: { target: CLICK_TARGETS },
  session_create: { kind: ["recording", "transcript"], outcome: OUTCOMES, reason: REASONS },
  transcript_submit: { outcome: OUTCOMES, reason: REASONS },
  upload_transfer: { outcome: OUTCOMES, reason: REASONS },
  upload_complete: { outcome: OUTCOMES, reason: REASONS },
  session_cancel: { outcome: OUTCOMES, reason: REASONS },
  session_delete: { outcome: OUTCOMES, reason: REASONS },
  upload_retry: { outcome: OUTCOMES, reason: REASONS },
  upload_cancel: { outcome: OUTCOMES },
  goal_save: { outcome: OUTCOMES, reason: REASONS },
  speaker_confirm: { outcome: OUTCOMES, reason: REASONS },
  report_section_view: { section: ["glance", "feedback", "counts", "transcript"] },
  interview_create: { outcome: OUTCOMES, reason: REASONS },
  interview_finish: { action: ["evaluate", "discard"], outcome: OUTCOMES, reason: REASONS },
  consent_accept: { source: ["banner", "settings"] },
  app_error: { kind: ["render", "route"] },
} as const satisfies Record<string, Record<string, readonly string[]>>;

export type EventName = keyof typeof EVENTS;
export type ClickTarget = (typeof CLICK_TARGETS)[number];
export type Reason = (typeof REASONS)[number];

type ParamValues<Schema> = {
  [Param in keyof Schema]: Schema[Param] extends readonly (infer Value)[] ? Value : never;
};

type OptionalReason<Params> = Omit<Params, "reason"> & Partial<Pick<Params, Extract<"reason", keyof Params>>>;

/** Outcome events may omit the reason on success. */
export type EventParams<Name extends EventName> = Name extends EventName
  ? keyof (typeof EVENTS)[Name] extends never
    ? Record<string, never>
    : Name extends "auth_error"
      ? ParamValues<(typeof EVENTS)[Name]>
      : OptionalReason<ParamValues<(typeof EVENTS)[Name]>>
  : never;
