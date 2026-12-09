# Product API contracts

**Audience:** API and web contributors.

Start with the [OpenAPI contract](../../onolys/api/openapi.json) for endpoint methods, statuses and request and response shapes. The [public schemas](public/) describe product requests, responses, rating cards and errors. The [MITI report schema](../../onolys/engine/src/onolys_engine/config/shared/schemas/report.schema.json) describes the report inside the report response. The [transcript schema](../../onolys/engine/src/onolys_engine/config/shared/schemas/transcript.v1.schema.json) describes a structured transcript upload.

## Public schema groups

| Group | Schemas |
| --- | --- |
| [Sessions](public/sessions/) | Session creation, details and lists. |
| [Audio](public/audio/) | Audio upload and limits. |
| [Rating](public/rating/) | Rating cards and rating requests and responses. |
| [Transcript](public/transcript/) | Speakers, speaker confirmation and transcript views. |
| [Runs](public/runs/) | Run requests, run views and lists, and report views and lists. |
| [Errors](public/errors/) | Public error responses. |

## Generate and verify

From the repository root, run:

```sh
uv run --frozen --package onolys-api python onolys/api/tools/gen_contracts.py
```

The generator writes OpenAPI and the generated public JSON schemas in their feature folders. Add `--check` to detect stale files without writing changes. [Contract generator](../../onolys/api/tools/gen_contracts.py)

The public error response schema is maintained by hand and checked against the API error model in CI. The web generation script reads OpenAPI and the engine report schema to generate its TypeScript definitions. [Error schema](public/errors/public-error-response.schema.json) · [Web generation script](../../onolys/web/package.json)

## Error response

| Field | Meaning |
| --- | --- |
| `schema_version` | Error envelope version. |
| `status` | The HTTP status, repeated in the body. |
| `message` | Public error summary: the fixed text of the error code, never details of this request. |
| `request_id` | Request identifier, when available. |
| `details[]` | One or more entries with `code` and `message`. Use the code to select client behavior. An entry may also carry a field path in `field`, a validation reason in `issue`, or the usage period in `period`. |

A field path uses slash-separated keys, such as `globals/cct/reason`. A dollar sign (`$`) indicates the entire input. Messages are fixed per code and paths omit submitted values.

## Spans and transcript evidence

- The `coded_span` field accepts either `start_ms` and `end_ms` as integer milliseconds, or `start_turn` and `end_turn` as zero-based turn indices. Supply one complete pair. Both ranges include the start and exclude the end. A turn range from 1 to 3 selects the second and third turns.
- Time ranges require timestamps and keep whole turns that overlap the range, as well as untimed turns in a partly timed transcript. A first run without a selected span uses the whole transcript. An explicit null span on a subsequent run also selects the whole transcript.
- `turn_id` identifies a transcript turn. In a report instance, evidence item or tip quote, `start` and `end` are Unicode code point offsets into that turn’s text. In the walking fixture, the Seeking Collaboration quote starts at offset 22 and ends at offset 67 in `t2`. [Report fixture](../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/report_no_rating.json)
