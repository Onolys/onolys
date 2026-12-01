# U03 audio upload rules and speaker samples

Built on U01 (#146). Eval imports product code only through leaf modules, so the shared audio detection sits in a new leaf, not in `onolys_api.audio` (banned for eval).

| Finding | Change | Checks |
| --- | --- | --- |
| [F-015](../chore-audit-20261201-0350/report.md#finding-f-015) | New leaf `onolys/api/src/onolys_api/audio_formats.py` holds `sniff` (moved from `audio/rules.py`) and `media_types`, derived from `constants.ACCEPTED_FORMATS`. Eval's `AUDIO_TYPES`, `audio_matches` and `MAX_AUDIO_BYTES` are deleted; eval start and complete use `media_types`, `sniff` and product `MAX_UPLOAD_BYTES`. Eval keeps its extension agreement check, its five extensions, intentional MIME acceptance and its separate multipart ceiling (`MAX_BODY_BYTES`). | `test_speaker_samples.py` (sniff and media types); product drift guard in `test_upload_limits.py` now targets `audio_formats`; eval `tests/uploads/test_audio_upload.py` uses the product ceiling. |
| [F-018](../chore-audit-20261201-0350/report.md#finding-f-018) | `speaker_samples(transcript, skip_unknown, max_chars, per_speaker)` in `transcription/transcript.py` is the one speaker projection. Product `sessions/inputs.py` keeps unknown-speaker skip, the 300-char snippet cap and turn count; eval `transcript_metadata` keeps unknown speakers, untruncated samples and its `{speaker, samples}` shape. Clinician selection stays in the callers. | Projection test covers both option sets; product session and eval upload tests run in CI (emulator). |

Defaults taken: eval media types are taken from the product table by extension key (same five formats, same MIME sets). Eval "complete" now sniffs the head and compares with the file extension (equivalent to the old per-extension check). Emulator-backed tests were not run locally; CI runs them. No cloud calls.
