# Compare response fixtures

These files record responses from the actual `/v1/compare` endpoints and the shipped
`eval/backend/src/onolys_eval_backend/reports/miti.yaml`. The first two groups use the synthetic
`eval/fixtures/compare/lines.json` scenario seeded into the Firestore emulator and select
two saved runs with `runs=`.

- `report-overview.json`, `report-deep-dive.json`, `report-analysis.json` (the `more-analysis` tab) and
  `reasoning.json` select the two MITI runs.
- `lines.json` and `turn.json` select a MITI run and a oneshot run to cover a lane without line-level output.
- `miti-parts.json` records the line and turn responses for a single parts run with two coded parts in one turn. The same test records the Compare fields from the saved engine report in `eval/backend/tests/compare/fixtures/miti-parts-report.json`.
- `miti-jev.json` records line, turn, global and global reasoning responses for a TypeSafe Jev run with scripted classifier decisions. The saved engine report, with a fixed creation timestamp, is in `eval/backend/tests/compare/fixtures/miti-jev-report.json`.

Refresh the fixtures from the repository root.

```sh
UPDATE_WEB_FIXTURES=1 firebase emulators:exec --only firestore,auth --config eval/firebase/firebase.json --project demo-test \
  'uv run --no-sync --package onolys-eval-backend pytest eval/backend/tests/test_web_fixtures.py'
```

The same test verifies the committed responses when `UPDATE_WEB_FIXTURES` is unset.
