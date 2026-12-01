# U04 product API runtime config single home

Built on U03 (#148).

| Finding | Change | Checks |
| --- | --- | --- |
| [F-011](../chore-audit-20261201-0350/report.md#finding-f-011) | One home per value. App tunables (`SESSION_CAP_DAY`, `AI_*`) default only in `Settings` (`config.py`); the Terraform module and root variables drop their defaults (`null` omits the env var), so infra passes a value only to override it. `constants.STT_TIME_LIMIT_S` is deleted (the poll ceiling is a `Settings` field). `constants.DEFAULT_MAX_DURATION_S` and every 20-minute fallback are deleted: `max_audio_s` comes only from `stt_providers.yaml` (`PresetResolver.max_audio_s` raises `ConfigError` when the entry or key is missing; `upload_limits` no longer swallows that; the validate handler requires the resolver; `SttParams.max_audio_s` has no value default). `.env.example` drops the duplicated tunable lines and points to `Settings`. | Product API unit suite (816 pass locally, emulator tests run in CI); new `max_audio_s` resolver test; `terraform test` (16 pass) and `fmt`. |

Defaults taken: Settings is the single home (the "or Terraform drops its default" option) because tests and local startup construct `Settings` directly. Deployed values are unchanged: each Terraform default equalled the `Settings` default (10, 5, 600, 480, 300, 30, 60, 15, 30, 60, false), so omitted env vars resolve to the same numbers. The STT poll ceiling stays a `Settings` field (1200 s); it is a runtime cap, separate from per-provider audio length. `upload_limits` fails loudly on a broken preset config instead of publishing a made-up 20-minute limit. No cloud calls.

Review (one reviewer): initial verdict changes needed; must-fix (measure_validate_memory.py caller) fixed; should-fix docs/docstring/tftest assertion applied; SttParams.max_audio_s kept optional (logged).
