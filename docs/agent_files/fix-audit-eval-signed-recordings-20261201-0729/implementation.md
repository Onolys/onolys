# Eval signed recording intake

[D07](../docs-repo-merge-20261130-2045/06-audit/02-dead-compatibility/TASKS.md#d07--eval-signed-recordings-and-transcript-intake) closes [F-090](../chore-audit-20261201-0350/report.md#finding-f-090) when its PR merges with passing CI.

- Eval sends recordings through authenticated preparation, a signed storage PUT, and authenticated completion. The form reports which step failed. Retrying a transfer after a lost response can reuse the write-once target. Retrying completion after a successful transfer skips the PUT.
- Multipart accepts JSON or plain-text transcripts and optional gold. Each file keeps its 1 MiB limit. The aggregate bound allows both files and 64 KiB for form fields and framing. The route still checks the bounded stream before accepting files, and both upload paths record ownership by authenticated UID.
- Eval web and backend CI use synthetic fixtures for signed upload success and failures, rejected multipart recordings, accepted transcripts and gold, and malformed or oversized request bodies. Existing emulator tests for transcription, status and concurrency now seed recordings through signed preparation and completion with the local blob adapter.

Local checks cover whitespace, Python lint, and eval web type checking, lint and build. CI runs the behavioral tests.
