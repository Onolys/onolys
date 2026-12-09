# Logs and sensitive data

**Audience:** maintainers and operators.

When investigating a failed session, look up the request ID in Cloud Logging and follow related session and run IDs. Use the step, status and error code to identify where the failure happened. When available, use elapsed time and attempt number to distinguish a retry from a final failure. [API log fields](../../../onolys/api/src/onolys_api/utils/log.py)

| Field | How to use it |
| --- | --- |
| `request_id`, `session_id`, `run_id` | Correlate related request, task and run events. |
| `step`, `status`, `attempt` | Read the stage and attempt outcome. |
| `error_code`, `exc_class` | Identify the public failure code and exception class. |
| `duration_ms`, `elapsed_s` | Inspect timing in the unit indicated by the field name. |
| `code_version`, `revision`, `client_version` | Identify the running service or client when that field is present. |

Product events use structured JSON and an allowlist of fields. The privacy filter removes text-like fields and bounds values. The API can pseudonymize user identifiers with the environment's HMAC key. Product and Eval events accept exceptions through `exc=` and retain only their class name when creating the log record. The logging filters also remove exception details from ordinary logger records. Provider error details pass through sanitization before entering structured engine logs. Keep recordings, transcripts, prompts and credentials out of log fields and support messages. [Privacy filter](../../../onolys/api/src/onolys_api/utils/log.py) · [Engine sanitizer](../../../onolys/engine/src/onolys_engine/implementation/utils/safe_log.py)

For public error envelopes use the [API contracts guide](../../contracts/README.md#error-response). The [report warnings reference](../reference/warnings.md) explains user-facing caveats.
