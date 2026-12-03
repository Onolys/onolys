"""Public guidance for error codes recorded on eval runs and units."""

from onolys_engine import SESSION_TOO_LONG_MESSAGE


def entry(title: str, explanation: str, fix: str) -> dict[str, str]:
    """Give the UI display text and a recovery action for a recorded error code."""
    return {"title": title, "explanation": explanation, "fix": fix}


RUN_ERROR_CATALOG = {
    "invalid_parameters": entry(
        'Invalid parameters',
        'The engine rejected the selected session parameters.',
        'Check the run config and the engine version, then rerun. If it keeps failing, search '
        'the logs for the unit.',
    ),
    "provider_unavailable": entry(
        'Provider unavailable',
        'The model provider remained unavailable after its retry attempts.',
        'Wait a few minutes and rerun the failed units.',
    ),
    "provider_error": entry(
        'Provider error',
        'The model provider returned an error while this unit was running.',
        'Rerun the unit. If it repeats, check the provider status and the unit logs.',
    ),
    "upstream_unavailable": entry(
        'Service unavailable',
        'A service this unit depends on was unavailable.',
        'Run again shortly.',
    ),
    "rate_limited": entry(
        'Rate limited',
        'The provider or API refused the request because there were too many in a short time.',
        'Wait a few minutes, then rerun. Lower concurrency if it keeps happening.',
    ),
    "timeout": entry(
        'Timed out',
        'The unit took longer than the allowed time and was stopped.',
        'Rerun. If it repeats, try a smaller session or a faster model or effort.',
    ),
    "deadline_exceeded": entry(
        'Deadline exceeded',
        'The unit ran past its deadline and was stopped.',
        'Rerun. If it repeats, try a smaller session or a faster model or effort.',
    ),
    "internal_error": entry(
        'Internal error',
        'Something went wrong on our side while running this unit.',
        'Rerun. If it repeats, open the unit logs and report the unit id.',
    ),
    "output_invalid": entry(
        'Invalid engine output',
        'The engine returned an answer that did not match its expected schema.',
        'Rerun. If it repeats, check the unit logs for the model and engine version.',
    ),
    "invalid_coded_span": entry(
        'Invalid coded span',
        'The coded span does not fit inside the transcript, or time spans were used without '
        'timestamps.',
        'Choose a valid span within the transcript and start a new run.',
    ),
    "session_too_long": entry(
        'Session too long',
        SESSION_TOO_LONG_MESSAGE,
        'Use a narrower coded span and start a new run.',
    ),
    "transcription_failed": entry(
        'Transcription failed',
        'The recording could not be transcribed.',
        'Upload a different file, or use a transcript.',
    ),
    "no_speech": entry(
        'No speech found',
        'No usable speech was found in the recording.',
        'Check the recording has audible speech, or upload a different file.',
    ),
    "speakers_not_separated": entry(
        'Speakers not separated',
        'The speakers could not be told apart in the recording.',
        'Use a recording with clearer separate speakers, or upload a transcript.',
    ),
    "enqueue_failed": entry(
        'Could not start',
        'Run failed to start: could not queue it for processing.',
        'Rerun to try again.',
    ),
    "configuration_error": entry(
        'Configuration unavailable',
        'The saved model configuration could not be used to run this unit.',
        'Start a new run. If it repeats, contact the team with the unit id.',
    ),
    "attempts_exhausted": entry(
        'Processing attempts exhausted',
        'The worker could not finish this unit within its allowed processing attempts.',
        'Start a new run. If it repeats, contact the team with the unit id.',
    ),
    "scheduler_error": entry(
        'Could not schedule the unit',
        'The service could not safely start or check this unit after repeated attempts.',
        'Start a new run. If it repeats, contact the team with the unit id.',
    ),
    "run_failed": entry(
        'Evaluation failed',
        'The evaluation could not complete this session.',
        'Try again. If it repeats, contact the team with the unit id.',
    ),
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
}
