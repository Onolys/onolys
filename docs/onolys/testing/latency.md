# Product latency checks

**Audience:** contributors and release operators.

Separate upload, transcription, clinician detection and coding time when investigating a slow session. The session status and structured worker events identify when work moved between stages. The engine's live fixture check measures the coding run. [Logs and sensitive data](../implementation/logging-and-phi.md)

The live check uses the engine's maintained fixture thresholds, including a 90-second p95 target and a 120,000-token per-run ceiling. It calls configured model providers and requires owner-authorized credentials. Its latency and token thresholds cover coding calls. [Check implementation](../../../onolys/engine/tools/live_check.py) · [Thresholds](../../../onolys/engine/tests/fixtures/miti/thresholds.yaml)

Transcription has a separate polling budget scaled by recording duration, bounded by the configured minimum and maximum. The model client also has per-route timeouts, retry limits and concurrency settings. Use those settings and the measured stage to interpret a slowdown. [Transcription task](../../../onolys/api/src/onolys_api/transcription/transcribe.py) · [Model client](../implementation/llm-client.md)
