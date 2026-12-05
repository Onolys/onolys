# Transcript format

**Audience:** clinicians, API clients, and contributors.

The product accepts a prepared transcript with `PUT /v1/sessions/{id}/transcript`. Send `application/json` for a structured transcript or `text/plain` for labeled text. The example below is a format excerpt from the shipped walking fixture. A complete upload must meet the input limits. [Fixture transcript](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/transcript.json)

```json
{
  "id": "t2",
  "speaker": "A",
  "text": "Thanks for coming in. Is it all right if we spend our time on that?",
  "start_ms": 55000,
  "end_ms": 105000
}
```

The JSON document contains a `turns` array in conversation order and can supply `language` and `duration_ms`. Each turn must have a unique ID, a nonblank speaker and text, and may specify `role` as `clinician` or `client`. Timestamps are optional and use milliseconds. If both timestamps are supplied, the end must be at or after the start. [Schema](../../../onolys/engine/src/onolys_engine/config/shared/schemas/transcript.v1.schema.json) · [Model](../../../onolys/engine/src/onolys_engine/implementation/core/transcript_v1.py)

For text input, begin each new turn with a speaker label and a colon. The parser keeps unlabeled continuation lines with the current turn. When consistent roles identify a single clinician across the complete structured transcript, that selection is used. Otherwise Onolys detects the clinician with one model call on the first ten turns of the two main speakers, before the monthly allowance is charged. A transcript with fewer than two speakers is rejected with `speakers_not_separated`. A speaker explicitly assigned both roles is a validation error. Speech recognition can supply `unknown` as a speaker and its timings are approximate. [Input parsing and limits](../../../onolys/api/src/onolys_api/utils/transcript_input.py)

An upload can contain up to 1 MiB of data, 5,000 turns and eight distinct speaker labels. It must contain at least 50 words, and each turn is limited to 20,000 characters. [Upload constants](../../../onolys/api/src/onolys_api/utils/constants.py)

The coded portion may be smaller than the stored transcript. Evidence uses `turn_id` and offsets into that turn. [Span and evidence conventions](../../contracts/README.md#spans-and-transcript-evidence)
