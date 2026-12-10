"""Public guidance for error codes recorded on eval runs and units."""

from onolys_api.utils.error_codes import ErrorCode


def entry(title: str, explanation: str, fix: str) -> dict[str, str]:
    """Give the UI display text and a recovery action for a recorded error code."""
    return {"title": title, "explanation": explanation, "fix": fix}


_ENTRIES = {
    ErrorCode.INVALID_PARAMETERS: (
        'Invalid parameters',
        'Check the run config and the engine version, then rerun. If it keeps failing, search '
        'the logs for the unit.',
    ),
    ErrorCode.UPSTREAM_UNAVAILABLE: (
        'Service unavailable',
        'Run again shortly.',
    ),
    ErrorCode.RATE_LIMITED: (
        'Rate limited',
        'Wait a few minutes, then rerun. Lower concurrency if it keeps happening.',
    ),
    ErrorCode.DEADLINE_EXCEEDED: (
        'Deadline exceeded',
        'Rerun. If it repeats, try a smaller session or a faster model or effort.',
    ),
    ErrorCode.INTERNAL_ERROR: (
        'Internal error',
        'Rerun. If it repeats, open the unit logs and report the unit id.',
    ),
    ErrorCode.OUTPUT_INVALID: (
        'Invalid engine output',
        'Rerun. If it repeats, check the unit logs for the model and engine version.',
    ),
    ErrorCode.INVALID_CODED_SPAN: (
        'Invalid coded span',
        'Choose a valid span within the transcript and start a new run.',
    ),
    ErrorCode.SESSION_TOO_LONG: (
        'Session too long',
        'Use a narrower coded span and start a new run.',
    ),
    ErrorCode.TRANSCRIPTION_FAILED: (
        'Transcription failed',
        'Upload a different file, or use a transcript.',
    ),
    ErrorCode.NO_SPEECH: (
        'No speech found',
        'Check the recording has audible speech, or upload a different file.',
    ),
    ErrorCode.SPEAKERS_NOT_SEPARATED: (
        'Speakers not separated',
        'Use a recording with clearer separate speakers, or upload a transcript.',
    ),
    ErrorCode.ENQUEUE_FAILED: (
        'Could not start',
        'Rerun to try again.',
    ),
    ErrorCode.CONFIGURATION_ERROR: (
        'Configuration unavailable',
        'Start a new run. If it repeats, contact the team with the unit id.',
    ),
    ErrorCode.ATTEMPTS_EXHAUSTED: (
        'Processing attempts exhausted',
        'Start a new run. If it repeats, contact the team with the unit id.',
    ),
    ErrorCode.SCHEDULER_ERROR: (
        'Could not schedule the unit',
        'Start a new run. If it repeats, contact the team with the unit id.',
    ),
    ErrorCode.RUN_FAILED: (
        'Evaluation failed',
        'Try again. If it repeats, contact the team with the unit id.',
    ),
    ErrorCode.PROVIDER_CREDITS_EXHAUSTED: (
        'Provider credits exhausted',
        'Contact the team with the unit id before rerunning.',
    ),
}

RUN_ERROR_CATALOG = {
    code.code: entry(title, code.message, fix) for code, (title, fix) in _ENTRIES.items()
}

# Keep guidance for stored outcomes that current workers no longer write.
RUN_ERROR_CATALOG.update({
    "provider_unavailable": entry(
        'Provider unavailable',
        ErrorCode.UPSTREAM_UNAVAILABLE.message,
        'Wait a few minutes and rerun the failed units.',
    ),
    "provider_error": entry(
        'Provider error',
        ErrorCode.INTERNAL_ERROR.message,
        'Rerun the unit. If it repeats, check the provider status and the unit logs.',
    ),
    "timeout": RUN_ERROR_CATALOG[ErrorCode.DEADLINE_EXCEEDED.code],
    "cancelled": entry(
        'Cancelled',
        'The run was cancelled before this unit finished.',
        'Rerun the run if you still need these units.',
    ),
    "gold_unavailable": entry(
        'Human reference unavailable',
        'The human reference for this session could not be loaded.',
        'Check the dataset session has a human reference, then rerun.',
    ),
    "unknown": entry(
        'Unknown error',
        'The unit failed but no error code was recorded.',
        'Open the unit logs to see what happened.',
    ),
})
