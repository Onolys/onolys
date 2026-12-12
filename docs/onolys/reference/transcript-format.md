# Transcript format

**Audience:** clinicians, API clients, and contributors.

Onolys makes the transcript from the recording. `GET /v1/sessions/{id}/transcript` returns it once transcription finishes. `clinician_speaker` is available after clinician detection finishes. The example below is a format excerpt from the shipped walking fixture. [Fixture transcript](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/transcript.json)

```json
{
  "id": "t2",
  "speaker": "A",
  "text": "Thanks for coming in. Is it all right if we spend our time on that?",
  "start_ms": 55000,
  "end_ms": 105000
}
```

The JSON document contains a `turns` array in conversation order and can carry `language` and `duration_ms`. Each turn has a unique ID, a nonblank speaker and text, and may specify `role` as `clinician` or `client`. Timestamps are optional and use milliseconds. If both timestamps are supplied, the end is at or after the start. [Schema](../../../onolys/engine/src/onolys_engine/config/shared/schemas/transcript.v1.schema.json) · [Model](../../../onolys/engine/src/onolys_engine/implementation/core/transcript_v1.py)

The worker queues a separate task for transcripts without a complete role assignment when the evaluation declares clinician detection. It identifies the clinician from the first ten turns of the two speakers with the most words. A transcript with a complete role assignment goes directly to scoring. The worker records the clinician on the session before queueing scoring. Transcription fails with `speakers_not_separated` if it finds fewer than two known speakers or the second-largest speaker accounts for less than 10% of all words. Speech recognition can label turns `unknown`, and its timings are approximate. [Transcription](../../../onolys/api/src/onolys_api/transcription/transcribe.py) · [Clinician detection](../../../onolys/api/src/onolys_api/pipeline/clinician_detection.py)

The coded portion may be smaller than the stored transcript. Evidence uses `turn_id` and offsets into that turn. [Span and evidence conventions](../../contracts/README.md#spans-and-transcript-evidence)
