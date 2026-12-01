# Property/fuzz and mutation tests

Added by the 2026-11-21 full-app review (`docs/agent_files/review-full-app-20261121/findings-fuzz-mutation.md`).

Tests run in CI, not locally ([infra rules](../rules/infra-rules.md), rule 2). The review's hypothesis, fast-check, schemathesis-smoke, mutmut and Stryker suites and their config (`api/tests/test_fuzz_review.py`, `web/src/__fuzz_review__/`, `[tool.mutmut]`, `stryker.conf.json`) are no longer in the tree, and no CI or nightly job runs property or mutation tests. If you add one, put it in `ci.yml` (under 5 minutes) or `nightly.yml`, not in a local runbook.

## On-demand schemathesis run

The one tool that still works without repo config. It is a deliberate manual run, kept local because no CI job covers it: it fuzzes a live api. Start the api with fake auth ([local-setup.md](local-setup.md#main-app-web--api), Mode B), then:

```bash
uvx schemathesis run onolys/api/openapi.json --url http://127.0.0.1:8000 -H 'Authorization: Bearer test:alice' --checks not_a_server_error,status_code_conformance,content_type_conformance,response_schema_conformance --max-examples 40 --phases examples,fuzzing,stateful
```

Known findings (F1/F2/F4/F8/F9) are in `findings-fuzz-mutation.md`; they may be stale.
