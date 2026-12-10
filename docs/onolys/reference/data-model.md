# Data model

**Audience:** maintainers and coding agents who read or change what the product stores.

The product keeps small, structured records in Firestore (Google's document database) and files in a Cloud Storage bucket. Here is what one session looks like after a recording is coded:

```text
sessions/s1                          the session itself
sessions/s1/recordings/…             audio metadata (the file is in the bucket)
sessions/s1/transcripts/current      the transcript
sessions/s1/ratings/draft            the autosaved change goal
sessions/s1/runs/r1                  one coding attempt
sessions/s1/reports/r1               its report, version 1
session_status/s1                    small progress record the browser listens to
```

## Firestore collections

| Path | What it holds |
| --- | --- |
| `users/{uid}` | Per-user settings: usage limit overrides (`limits`). |
| `usage/{uid}_{YYYY-MM}` | Counters for one user in one UTC month: `runs` (upload units charged) and `interviews`. A session's `charge` (`state` `held` or `refunded`, `month`, `units`) records which month doc it was charged to and whether it was given back. An interview records `reservation_month`. Per-user cap overrides live in `users/{uid}.limits.<kind>.month`. Old day-keyed docs are never read. See [Usage](../concepts/usage.md). |
| `sessions/{sid}` | The session: owner, state, step, change goal, `clinician_speaker` and, when the clinician was detected, `clinician_detection` (`speaker`, `model`, `metrics`), upload details, flags. |
| `sessions/{sid}/recordings/{id}` | Audio metadata: storage address, size, duration, format, hash. The file is in the bucket. |
| `sessions/{sid}/transcripts/current` | The session's one current transcript, from speech-to-text. |
| `sessions/{sid}/ratings/{id}` | A saved change goal and optional clinician rating card. |
| `sessions/{sid}/ratings/draft` | The autosaved card. Each save replaces it. |
| `sessions/{sid}/runs/{run_id}` | One coding attempt: inputs, status, stage, attempts, usage. |
| `sessions/{sid}/reports/{run_id}` | The final output of that run, with a `version` number that counts up per session. |
| `session_status/{sid}` | A small mirror of progress with no transcript or report text. The browser listens to it. |
| `interviews/{id}` | A practice interview: scenario, voice, state, duration. |
| `feature_flags/{name}` | One feature flag, edited by hand in the Firebase console. See [Feature flags](#feature-flags). |
| `idempotency/{hash}` | The first response to a session-creation request, so a retry with the same `Idempotency-Key` returns the same session. The id is a SHA-256 of the user and the key. Code ignores entries older than 24 hours. |

`transcripts/current` has a fixed id because a session has only one transcript. It is its own document, not a field on the session, because transcripts are large and the session document is updated often. The `session_status` document gets a Firestore time-to-live (`expire_at`) only for the short record left by a discarded upload, which Firestore deletes after 7 days. Other status documents have no expiry.

Sources: [names and ids](../../../onolys/api/src/onolys_api/utils/constants.py), [paths](../../../onolys/api/src/onolys_api/utils/paths.py), [session and status models](../../../onolys/api/src/onolys_api/sessions/models.py), [user and usage models](../../../onolys/api/src/onolys_api/usage/docs.py), [run model](../../../onolys/api/src/onolys_api/runs/docs.py), [rating drafts](../../../onolys/api/src/onolys_api/rating/docs.py), [report publication](../../../onolys/api/src/onolys_api/sessions/publication.py), [interviews](../../../onolys/api/src/onolys_api/voice/docs.py), [sweep](../../../onolys/api/src/onolys_api/sessions/sweep.py) and [status expiry](../../../onolys/infra/modules/runtime-core/main.tf).

## Feature flags

A feature flag is an on/off switch the owner flips without a deploy. Each flag is one document, `feature_flags/{name}`. Three flags are registered:

| Flag | What it gates |
| --- | --- |
| `app_access` | Signing in to the app at all. A signed-in user without it gets `403 no_access` from every route except `GET /v1/me`. |
| `coding_miti` | Starting a coding session (`POST /v1/sessions`). |
| `ai_interview` | The practice interview. |

Every flag is **off by default**: no document, or a document without `enabled: true`, means off. Here is a document that turns `coding_miti` on for two people only:

```text
feature_flags/coding_miti
  enabled:   true
  memberOf:  ["tester@example.com", "second@example.com"]
```

Both fields are optional:

| Field | Type | Meaning |
| --- | --- | --- |
| `enabled` | boolean | The switch. Only `true` turns the flag on. |
| `memberOf` | list of emails | When not empty, only these users get the flag. When empty or missing, everyone does. |

Rules the API applies:

1. No document, `enabled` missing, `enabled: false` or a non-boolean `enabled`: off for everyone, whatever `memberOf` holds.
2. `enabled: true` and `memberOf` empty or missing: on for everyone.
3. `enabled: true` and `memberOf` not empty: on only for callers whose email is in the list.

Emails are compared lowercased and stripped of spaces, on both sides. A field of the wrong type (for example `enabled: "true"` as text) counts as unset, so a typo reads as off. A caller whose email is not verified has no email for matching, so a list never matches them.

Clients have no access to this collection. The Firestore rules deny everything except `session_status`, so only the API (Admin SDK) reads it. To edit a flag, open the Firebase console for the environment, go to Firestore Database, and create or edit `feature_flags/{name}`. Changes show up within a couple of minutes (see [configuration](configuration.md#feature-flags)).

Sources: [flag document](../../../onolys/api/src/onolys_api/flags/docs.py), [evaluation](../../../onolys/api/src/onolys_api/flags/service.py), [names and defaults](../../../onolys/api/src/onolys_api/utils/constants.py), [Firestore rules](../../../onolys/firebase/firestore.rules).

## The 500 KB rule

A Firestore document can hold at most 1 MB. When a transcript or report is larger than `MAX_INLINE_BYTES` (500 KB), the API writes the JSON to the session bucket and the Firestore document keeps a pointer (key, address and size) instead. Smaller payloads stay inside the document. [Constant](../../../onolys/api/src/onolys_api/utils/constants.py) · [Packing](../../../onolys/api/src/onolys_api/external/gcs/blobs.py)

## Why the browser reads through the API

The browser may read one thing straight from Firestore: its own `session_status` document, so progress updates arrive live. Every other path is denied by the rules. Transcript and report content carry sensitive text, so the API is the only reader. It checks that the caller owns the session, follows any bucket pointer, and sends `Cache-Control: private, no-store` so nothing is cached. [Firestore rules](../../../onolys/firebase/firestore.rules) · [No-store headers](../../../onolys/api/src/onolys_api/utils/http.py) · [Report route](../../../onolys/api/src/onolys_api/routes/runs.py)

## Why sub-collections, not one document

- A document is limited to 1 MB; transcripts, runs and reports together would exceed it.
- Progress updates are frequent. In one big document, every update would rewrite all of it.
- The API and the worker both write. Separate documents rarely collide.
- A session has many runs and many reports.
- Firestore rules allow or deny a whole document. They cannot hide single fields, so the browser-readable status must be its own small document.

## Session bucket layout

The session bucket (`SESSION_BUCKET`, one per environment) holds files only.

| Key | Holds | Kept |
| --- | --- | --- |
| `uploads/{uid}/{sid}/{upload_id}` | An upload that has not been checked yet | Deleted after 1 day by a bucket rule |
| `{uid}/{sid}/audio/original.<ext>` | The user's file, unchanged | With the session |
| `{uid}/{sid}/audio/canonical.flac` | One standard format (16 kHz mono FLAC) for speech-to-text | With the session |
| `{uid}/{sid}/transcripts/{candidate}.json` | A transcript over 500 KB. Each delivery writes to a unique key. | With the session |
| `{uid}/{sid}/transcript.json` | An existing transcript stored at the fixed key | With the session |
| `{uid}/{sid}/reports/{run_id}-{candidate}.json` | The report, only when over 500 KB | With the session |
| `{uid}/{sid}/runs/{run_id}/attempts/{attempt}-{candidate}/code.json`, `tips.json` | Coding and tips artifacts of one attempt | With the session |

The transcript document stores the winning object’s pointer. Reads follow that pointer, including pointers to the fixed key. [Transcription worker](../../../onolys/api/src/onolys_api/transcription/transcribe.py) · [Transcript reader](../../../onolys/api/src/onolys_api/sessions/docs.py)

Sources: [blob keys](../../../onolys/api/src/onolys_api/utils/constants.py), [validation](../../../onolys/api/src/onolys_api/audio/validate.py) and [bucket rule](../../../onolys/infra/modules/runtime-core/main.tf).

## Why uploads go to a temporary prefix first

The browser uploads straight to Cloud Storage with a signed URL. A signed URL is a link that lets the holder PUT one file to one path for a short time. Here it lasts 15 minutes and allows up to 300 MB. Going direct matters because Cloud Run limits a request body to 32 MB ([Cloud Run limits](https://cloud.google.com/run/quotas)), and the API stays free for other requests.

The file is untrusted until the worker validates it, so it lands in `uploads/`. The signed URL allows only that one temporary path. An upload that is never completed deletes itself after a day. After validation the worker writes `original` and `canonical.flac`, then deletes the temporary object. To play audio back, the API issues a signed GET link that lasts 5 minutes. [Upload code](../../../onolys/api/src/onolys_api/audio/uploads.py) · [Limits](../../../onolys/api/src/onolys_api/utils/constants.py)

## Upload and storage flow

```mermaid
flowchart TD
    Ask["Browser asks the API for an upload URL"] -->|"signed PUT URL, 15 min"| Put["Browser PUTs the file to uploads/"]
    Put -->|"POST complete, API queues validate"| Validate["Worker validates"]
    Validate -->|"writes original and canonical.flac, deletes the temp file"| Rec["recordings document"]
    Rec -->|"queues transcribe"| Trans["Worker transcribes"]
    Trans -->|"saves the transcript"| Cur["transcripts/current"]
    Cur -->|"queues detection"| Detect["Worker identifies the clinician"]
    Detect -->|"reserves and queues the run"| Run["runs/run_id"]
    Run -->|"publishes the report"| Rep["reports/run_id"]
    Rep -->|"GET report, API resolves any pointer"| Read["Browser shows the report"]
```
Source: [upload URL and completion](../../../onolys/api/src/onolys_api/routes/audio.py), [validation](../../../onolys/api/src/onolys_api/audio/validate.py), [transcription](../../../onolys/api/src/onolys_api/transcription/transcribe.py), [clinician detection](../../../onolys/api/src/onolys_api/pipeline/clinician.py), [report publication](../../../onolys/api/src/onolys_api/sessions/publication.py) and [report route](../../../onolys/api/src/onolys_api/routes/runs.py).

See also the [session lifecycle](../concepts/session-lifecycle.md) for the states a session moves through, and the [eval data shape](../../eval/implementation/eval-infrastructure.md#why-eval-has-its-own-data-shape).
