# Evaluation dataset reference

Audience: eval users and dataset maintainers.

For `annomi`, `eval/datasets/annomi/manifest.yaml` points to the source CSV and `mapping.yaml` defines four labeled MITI counts. Fetching caches the CSV and its provenance. Conversion prepares per-session `transcript.json` and `gold.json` files for the private dataset bucket. See [what each source measures](../concepts/datasets.md).

## Preparation

Set a cache path outside the checkout using `--cache` to override the default under the user's home directory. The commands below show the CLI options without downloading material or accessing GCP. Run from the repository root after syncing the workspace's conversion dependencies.

```sh
uv sync --frozen --all-packages --extra convert
uv run --directory eval/core --no-sync python -m onolys_eval fetch --help
uv run --directory eval/core --no-sync python -m onolys_eval convert --help
uv run --directory eval/core --no-sync python -m onolys_eval upload --help
```

Use `fetch <dataset-id>`, then `convert <dataset-id>`, then `upload <dataset-id>` with the same cache. Review conversion warnings before uploading. Publication needs authorized credentials, `GCP_PROJECT` and `DATASETS_BUCKET`. The uploader rejects gold with parse warnings and publishes the listing manifest only after uploading the session files.

| Repository field | What it controls |
|---|---|
| `source_format`, `source_files` | The converter and input files for a non-PDF source. The default format is PDF. |
| PDF session URLs | Paired coded and uncoded documents. The uploader also includes reference audio when a session declares an audio URL. |
| `sessions_from_source` | Derive the session list from the fetched dataset. |
| `label_scheme`, `source_media`, `transcript_origin`, `overlaps_with` | Provenance and scope that help interpret the comparison. |
| `change_goal`, `coded_span` | Per-session coding inputs. Transcript turn ranges are zero-based with an exclusive end. |
| `mapping.yaml` and `overrides/<session>.yaml` | Map source labels to MITI and repair specific parsed fields where the converter supports overrides. |

## Formats and converters

| `source_format` | Dataset IDs | Converter |
|---|---|---|
| `pdf` | `casaa-miti421-video2013`, `casaa-miti-practice` | [PDF](../../../eval/core/src/onolys_eval/convert/pdf.py) |
| `annomi_csv` | `annomi` | [AnnoMI](../../../eval/core/src/onolys_eval/convert/annomi.py) |
| `annosum_csv` | `annosum-mi` | [AnnoSUM-MI](../../../eval/core/src/onolys_eval/convert/annosum.py) |
| `automisc_zip` | `automisc-human` | [AutoMISC](../../../eval/core/src/onolys_eval/convert/automisc.py) |
| `mitags_csv` | `mi-tags-sample` | [MI-TAGS](../../../eval/core/src/onolys_eval/convert/mitags.py) |
| `welivita_csv` | `welivita-mi` | [Welivita](../../../eval/core/src/onolys_eval/convert/welivita.py) |
| `hlqc_zip` | `hlqc` | [HLQC](../../../eval/core/src/onolys_eval/convert/hlqc.py) |
| `phac_html` | `phac-en` | [PHAC](../../../eval/core/src/onolys_eval/convert/phac.py) |

## Published objects and identity

| Bucket object | Contents |
|---|---|
| `datasets/<id>/manifest.json` | Resolved metadata, session list, dataset label coverage and notes, and a canonical gold hash and task preflight metadata per published item. |
| `datasets/<id>/<session>/transcript.json` | `transcript.v1` turns with speaker roles. |
| `datasets/<id>/<session>/gold.json` | `gold.v1` with available counts, ratings, line labels, quality label and provenance. |
| `datasets/<id>/<session>/raw/` | Paired PDFs and `audio.mp3` when the session declares a recording. |

The backend verifies declared hashes before pinning gold for a run. If the manifest omits the hash map, the backend discovers gold from object presence. If a published map declares gold and that object is missing or changed, the launch fails for that input. Give an item a new ID when its human labels or transcript change. Keep dataset material in the private cache and bucket. [Manifest model](../../../eval/core/src/onolys_eval/manifest.py), [publisher](../../../eval/core/src/onolys_eval/upload.py), [core rules](../../rules/core-rules.md).

The catalog shows a dataset for a task when at least one published session can run it. Coding checks readiness inside the saved coded span. Clinician detection needs two known speakers in the full transcript. The session picker uses published transcript validation and object presence. Human labels and recording availability do not restrict task selection. A manifest that omits task preflight treats a session with a published transcript as potentially eligible and relies on launch and execution to check the transcript. After deploying a backend that reads task preflight metadata, publish the same converted assets again to add it while keeping the session IDs.

The preview selects a transcript with human behavior codes when the published metadata identifies one. It joins codes by turn ID and returns at most 12 turns, with up to 500 characters per turn. The dialog shows the turns in order with **P** for the clinician, **C** for the client and the original speaker label when the role is unknown. Playback uses a 15-minute signed URL when the private bucket contains a published `raw/audio.mp3` for a listed session. The preview prefers a recording from the same session and can use another session in the dataset. The dataset picker labels `source_media` as original source media. When Eval has only a transcript preview and the original dataset includes audio or video, the dialog links to the dataset's source page.
