# D11 eval compare fixtures and old gold guards

| Finding | Change | Checks |
| --- | --- | --- |
| [F-179](../chore-audit-20261201-0350/report.md#finding-f-179) | Delete the frozen converter characterization suite and its 20 gold files, and the `gold.v1.schema.json` file that only one test read. Generate the compare fixtures engine-ready in `fixtures/compare/builder.py` (padded turns, distinct volleys and quotes, three repeats where the old adapter added one) and delete the 100-line projection adapter from `backend/tests/helpers/compare_seed.py`. | Per-converter tests and the gold model tests (strict, partial, summaries) remain. Compare seeding still runs the real launch, scheduler, worker and pinned engine; the compare, web-fixture and scheduler emulator suites and the builder drift test cover fixture loading, multi-run comparison, label coverage and missing-data cases with synthetic records. |

Defaults taken: the gold model remains validated by `Gold.model_json_schema()` in tests rather than a published file; fixture rationales now name the turn they sit on, so compare snapshots changed accordingly; the PDF converter tests that need the optional `convert` extra were not run locally.
