---
status: candidate
summary: Dependency advisory scans and local environment file guards
date: 2026-12-01
---
# Security remediation for dependency and environment guards

[Stage 01 security tracking](../docs-repo-merge-20261130-2045/06-audit/TASKS.md#01-security)

| Finding | Candidate change | Evidence |
| --- | --- | --- |
| [F-078](../chore-audit-20261201-0350/report.md#finding-f-078) | Pin the CI path-filter checker to js-yaml 4.3.2. | npm flagged the base lockfile in the advisory step. The updated lockfile returned zero advisories. Commit `e3fe8e40`. |
| [F-147](../chore-audit-20261201-0350/report.md#finding-f-147) | Ignore conventional local environment files at any repository depth. | `git check-ignore --no-index` matched the root, API, backend and both web examples of secret file paths. The two tracked templates and public emulator configuration stayed visible to Git. Commit `4ae541c3`. |
| [F-148](../chore-audit-20261201-0350/report.md#finding-f-148) | Scan the four npm lockfiles and the Python workspace lockfile. The scan jobs have four-minute ceilings and feed `repo-required`. | Ran the workflow step bodies against all five lockfiles. All returned zero advisories. An old npm lockfile produced an advisory diagnostic. Missing lockfiles produced scanner-failure diagnostics for npm and Python. OSV-Scanner's pinned release checksum verified. Commit `557d8170`. |

The first run of the npm checks also found a critical cross-spawn advisory in both web lockfiles. Both now resolve 7.1.2 using the lock entry from [Dependabot PR #104](https://github.com/Onolys/onolys/pull/104), verified against the npm registry. This resolves the advisory within ESLint's existing dependency range and allows the advisory gate to start without a waiver.

The principal reviewed the lockfile changes, ignore rules and workflow diff and found no merge-blocking issue. Workflow lint and `git diff --check` passed. The existing path-filter job and GitHub Actions results remain part of candidate verification. Mark the findings closed after merge and passing verification. GitHub returned no required-status-check rule for `main` during this review, so the repository-level enforcement of `repo-required` remains a separate policy step.

[PR #106](https://github.com/Onolys/onolys/pull/106) and [PR #108](https://github.com/Onolys/onolys/pull/108) take merge precedence.
