---
status: in-progress
summary: Audit review waves, shipping and sequential remediation through the docs rebuild
date: 2026-12-01
---
# Tasks for 06 Audit

[PRD](PRD.md) · [Approved objective](../../chore-audit-20261201-0350/objective.md) · [Ranked findings](../../chore-audit-20261201-0350/report.md)

## Audit and approval

| Task | Work | Depends on | Status | Evidence |
| --- | --- | --- | --- | --- |
| A01 | Prepare `chore/audit` from merged PR #103 and delete retired audit artifacts in the first commit | PR #103 | done | `a32095c5` |
| A02 | Wave 0: draft eval objective and resolve G1 | A01 | done | `8db4403c` |
| A03 | Independent principal pass before reading partials | A02 | done | `a084c5c3` |
| A04 | Wave 1: A1 product API and A2 engine | A02 | done | `6b0676f5`, `e2874ba5` |
| A05 | Wave 2: A3 product web and A4 eval core/backend | A04 | done | `1d270f76`, `7d9776be` |
| A06 | Wave 3: A5 eval web and A6 docs and rules | A05 | done | `94250d0e`, `3f76ba6e` |
| A07 | Waves 4–5: A7 duplicates, A8 app security, A9 infrastructure security | A06 | done | `c31c4dfd`, `508519ad`, `4545e676` |
| A08 | Wave 6: A10 synthesize ranked findings and resolve G2 | A03–A07 | done | [Report](../../chore-audit-20261201-0350/report.md) |
| A09 | Verify and merge the audit PR | A08 | done | [Independent verification](../../chore-audit-20261201-0350/independent-verification-2026-12-01.md). [Audit PR #105](https://github.com/Onolys/onolys/pull/105) merged as `0a185638`. |

## Remediation after the audit PR

| Order | Group | Findings | Depends on | Status |
| --- | --- | ---: | --- | --- |
| 01 | Security | 20 | A09 | done |
| 02 | [Dead and compatibility](02-dead-compatibility/TASKS.md) | 34 | 01 merged | done |
| 03 | [Duplicates](03-duplicates/TASKS.md) | 32 | 02 merged | done · [closure in #171](https://github.com/Onolys/onolys/pull/171) |
| 03a | Make jscpd blocking in a dedicated PR | — | 03 merged, with zero configured duplicates | done · [#171](https://github.com/Onolys/onolys/pull/171) |
| 04 | [Rules and reliability](04-rules-reliability/TASKS.md) | 76 | 03a merged | implemented · `fix/audit-final` CI and merge pending |
| 05 | [Mission and eval objective](05-mission-eval/TASKS.md) | 10 | 04 changes on branch | implemented · `fix/audit-final` CI and merge pending |
| 07 | Docs rebuild | 27 | `fix/audit-final` merged | todo |

### 01 Security

Address the S2 private-input, preview isolation and deploy trust boundaries first. Close the S3/S4 application and infrastructure issues in scoped PRs, with defensive evidence and synthetic inputs. Use authorization, negative-path and privacy regression tests for app changes. Validate infrastructure and CI changes statically and in authorized non-live CI. Run the security review for each security PR.

| Scope | Findings or dependency | Verification |
| --- | --- | --- |
| Offline mobile Auth startup | Enables browser verification of the preview replacement | [#107](https://github.com/Onolys/onolys/pull/107) merged as `83e6d573`. Product web CI passed the mobile dialog smoke test and its check that emulator Auth initialization makes no Google script request. The separate mobile upload investigation in F-063 remains open. |
| PR preview and cleanup retirement | F-002, F-003 | [#108](https://github.com/Onolys/onolys/pull/108) removes the privileged workflows, preview-only runtime and Terraform IAM declarations. Its CI checks cover mocked Terraform, API configuration and CORS, and synthetic browser journeys. See the [boundary review](../../fix-audit-preview-boundary-20261201/README.md). Effective staging IAM and cleanup of surviving cloud preview resources are deferred to the owner. |

See the [stage 01 closure map](security-closure.md) for merged findings and remaining work.

### 02 Dead and compatibility

Remove legacy contracts, branches, settings, aliases, test-only symbols and parallel entry points tracked by the report. Use the approved defaults and preserve the current supported input, report and dataset workflows. Regenerate affected contracts and fixtures. Exercise the surviving paths, including signed recordings and transcript input. Apply core rules for any engine or dataset changes.

### 03 Duplicates

Reconcile shared code, provider and route configuration, and reusable UI and CI behavior using one maintained source for each shared decision. Preserve independent environment permissions, input scope and current product/eval behavior. Verify representative consumers and rerun the configured duplicate scan. Mark findings already closed by earlier removals.

### 03a Make jscpd blocking

The pinned scan found zero clones on [main at `a3ba4099`](https://github.com/Onolys/onolys/actions/runs/46721629883/job/142908305378). [#171](https://github.com/Onolys/onolys/pull/171) makes the check blocking. See [U16](03-duplicates/TASKS.md#u16--03a-make-the-jscpd-ci-check-blocking) for the clean and duplicate CI results.

### 04 Rules and reliability

One PR from `fix/audit-final` will carry the remaining stage 04 changes and all of stage 05. GitHub CI and merge are pending.

Fence stale product worker effects, validate conflicting speaker roles, preserve eval usage across retries, and clean up rejected report blobs. Fix the independently verified product upload race, transcription client, hidden errors, rules violations, unsupported defaults and evidence-backed quality issues. Use regression tests for interleavings, provider stubs, failure classification, responsive views and eval contract cases. Investigate the mobile upload failure through existing CI logs. F-064's scale-shard finding closed earlier in #106. See the [closure evidence](security-closure.md). Verify affected behavior using local static checks and existing CI test jobs.

### 05 Mission and eval objective

Keep report uncertainty caveats specific and use the same per-line capability in eval scoring and drill-down. Align configured input limits and the user-facing coded-span control with the approved scope. Make reference compatibility and comparison equivalence explicit and preserve traceable metrics and predictions. Use synthetic cases for equivalent and incompatible comparisons and check error states, citeable evidence and unchanged output for supported inputs.

### 07 Docs rebuild

The path-only API test in [F-199](../../chore-audit-20261201-0350/report.md#finding-f-199) was removed on `fix/audit-final` in `6698091b`. Update the scripts README link when the setup guide moves in the docs rebuild. Follow the [07 PRD](../07-docs-rebuild/PRD.md). Apply the docs findings against the final code, refresh the current architecture and source references, and verify links, indexes, accepted setup commands and documentation rules in CI. Include the docs associated with each earlier code change in that change's PR.

Carried items: docs still hardcode Firebase CLI 15.37.0 (`docs/testing/local-setup.md`, `onolys/web/README.md`, `onolys/web/tests/e2e/README.md`, `onolys/api/README.md`); point them at `.github/firebase-tools-version` (U09, [#157](https://github.com/Onolys/onolys/pull/157)).

## Tracking and verification

Create fix tasks per scoped PR and list every finding it addresses. A finding is closed when the PR merges and applicable verification passes. Record the merged PR and verification in the report or its linked fix tracker. Run scoped regression tests through the repo's CI, and use the existing merge gates for each PR. Start the docs rebuild after the combined stage 04 and 05 PR merges. Deferred owner checks, including [live cutover verification](../04-ci-deploy/cutover-runbook.md#deferred-owner-follow-ups) and [docs review](../07-docs-rebuild/PRD.md#manual-steps), do not gate these PRs or the docs rebuild.
