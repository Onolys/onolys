---
status: done
summary: Independent static verification of the whole-repo audit
date: 2026-12-01
---
# Independent audit verification

The independent passes read the mission, eval objective, repository rules and current product API, engine, web, eval, docs, CI, Docker and Terraform sources before reading the existing findings. They used read-only source inspection. They did not deploy, call models or inspect customer data.

Six distinct findings are tracked as [F-194 through F-199](report.md#independent-verification-findings). Existing findings retain their IDs. The passes confirmed the upload race, the tips failure handling, the broken local setup, the hidden coded span, preview trust, clipboard duplication, repeated limits, the unused endpoint abstraction, upload failure handling and mutable deploy inputs. The report also records the case where advertised gold disappears between discovery and import. [Ranked report](report.md)

GitHub's Actions API reported `prod-pr-preview`, `prod-pr-preview-cleanup`, `prod-deploy-staging` and `eval-deploy` as `disabled_manually`. Source review found that an enabled cleanup workflow would run on a same-repository docs-only PR close. Staging and eval deploy scope can also permit a main merge when earlier source changes are pending or no baseline is available. The audit ships with those workflow settings unchanged. [Audit task tracker](../docs-repo-merge-20261130-2045/06-audit/TASKS.md)
