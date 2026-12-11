"""Public guidance for error codes recorded on eval runs and units."""

from onolys_api.utils.error_codes import ErrorCode

_ENTRIES = {
    ErrorCode.INVALID_PARAMETERS: (
        'Invalid parameters',
        'Check the run config and the engine version, then rerun. If it keeps failing, search the logs for the unit.',  # noqa: E501
    ),
    ErrorCode.TRANSCRIPT_INVALID: (
        'Could not read transcript',
        'Check the transcript source and start a new run.',
    ),
    ErrorCode.EMPTY_TRANSCRIPT: (
        'Transcript too short',
        'Choose a transcript with more speech and start a new run.',
    ),
    ErrorCode.CONFLICT: (
        'Matching run already exists',
        'Submit the same settings again to open a matching run or repeat the launch.',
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
    code.code: {"title": title, "explanation": code.message, "fix": fix}
    for code, (title, fix) in _ENTRIES.items()
}
