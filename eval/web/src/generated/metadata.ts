// Generated from the eval backend OpenAPI by npm run gen:api.
export const ACTIVE_RUN_STATES = [
  "queued",
  "running"
] as const;

export const ERROR_CATALOG = {
  "attempts_exhausted": {
    "explanation": "The worker could not finish this unit within its allowed processing attempts.",
    "fix": "Start a new run. If it repeats, contact the team with the unit id.",
    "title": "Processing attempts exhausted"
  },
  "configuration_error": {
    "explanation": "The saved model configuration could not be used to run this unit.",
    "fix": "Start a new run. If it repeats, contact the team with the unit id.",
    "title": "Configuration unavailable"
  },
  "conflict": {
    "explanation": "Conflict.",
    "fix": "Submit the same settings again to open a matching run or repeat the launch.",
    "title": "Matching run already exists"
  },
  "deadline_exceeded": {
    "explanation": "This took too long. Try again, or start a new session.",
    "fix": "Rerun. If it repeats, try a smaller session or a faster model or effort.",
    "title": "Deadline exceeded"
  },
  "empty_transcript": {
    "explanation": "The transcript is empty or too short.",
    "fix": "Choose a transcript with more speech and start a new run.",
    "title": "Transcript too short"
  },
  "enqueue_failed": {
    "explanation": "Run failed to start: could not queue it for processing.",
    "fix": "Rerun to try again.",
    "title": "Could not start"
  },
  "internal_error": {
    "explanation": "Something went wrong on our side. Try again, or start a new session.",
    "fix": "Rerun. If it repeats, open the unit logs and report the unit id.",
    "title": "Internal error"
  },
  "invalid_coded_span": {
    "explanation": "Choose a valid coded_span within the transcript; time spans require timestamps.",
    "fix": "Choose a valid span within the transcript and start a new run.",
    "title": "Invalid coded span"
  },
  "invalid_parameters": {
    "explanation": "The request could not be run with this input.",
    "fix": "Check the run config and the engine version, then rerun. If it keeps failing, search the logs for the unit.",
    "title": "Invalid parameters"
  },
  "no_speech": {
    "explanation": "No usable speech was found in the recording.",
    "fix": "Check the recording has audible speech, or upload a different file.",
    "title": "No speech found"
  },
  "output_invalid": {
    "explanation": "The engine returned an answer that did not match its schema.",
    "fix": "Rerun. If it repeats, check the unit logs for the model and engine version.",
    "title": "Invalid engine output"
  },
  "provider_credits_exhausted": {
    "explanation": "Something went wrong on our side. Try again later.",
    "fix": "Contact the team with the unit id before rerunning.",
    "title": "Provider credits exhausted"
  },
  "rate_limited": {
    "explanation": "Too many requests. Try again shortly.",
    "fix": "Wait a few minutes, then rerun. Lower concurrency if it keeps happening.",
    "title": "Rate limited"
  },
  "run_failed": {
    "explanation": "The run failed. Start a new session.",
    "fix": "Try again. If it repeats, contact the team with the unit id.",
    "title": "Evaluation failed"
  },
  "scheduler_error": {
    "explanation": "The service could not safely start or check this unit after repeated attempts.",
    "fix": "Start a new run. If it repeats, contact the team with the unit id.",
    "title": "Could not schedule the unit"
  },
  "session_too_long": {
    "explanation": "The coded portion exceeds 25 minutes; supply a narrower coded_span.",
    "fix": "Use a narrower coded span and start a new run.",
    "title": "Session too long"
  },
  "speakers_not_separated": {
    "explanation": "The speakers could not be told apart.",
    "fix": "Use a recording with clearer separate speakers, or upload a transcript.",
    "title": "Speakers not separated"
  },
  "transcript_invalid": {
    "explanation": "The transcript could not be read.",
    "fix": "Check the transcript source and start a new run.",
    "title": "Could not read transcript"
  },
  "transcription_failed": {
    "explanation": "The recording could not be transcribed. Upload a different file.",
    "fix": "Upload a different file, or use a transcript.",
    "title": "Transcription failed"
  },
  "upstream_unavailable": {
    "explanation": "A service we depend on is unavailable. Try again shortly.",
    "fix": "Run again shortly.",
    "title": "Service unavailable"
  }
} as const;

export const GLOBAL_RATING_IDS = [
  "cct",
  "sst",
  "partnership",
  "empathy"
] as const;

export const LINE_MULTI = "multi" as const;

export const LINE_NONE = "none" as const;

export const LINE_TABLE_EVALUATION = "miti" as const;

export const MAX_COMPARE_COMBOS = 4 as const;

export const MAX_GOLD_BYTES = 1048576 as const;

export const MAX_UNITS = 499 as const;

export const MAX_UPLOAD_BYTES = 314572800 as const;

export const NO_LINE_OUTPUT = "no line-level output" as const;

export const SUBMISSION_START_TIMEOUT_MS = 30000 as const;

export const TERMINAL_RUN_STATES = [
  "done",
  "failed",
  "cancelled",
  "partial"
] as const;
