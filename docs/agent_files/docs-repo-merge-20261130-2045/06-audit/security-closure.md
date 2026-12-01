# Stage 01 security closure

Use the [ranked report](../../chore-audit-20261201-0350/report.md) as evidence and [06 Audit tasks](TASKS.md) for group order. PR links carry the recorded review and required CI checks for the source revision. The table tracks repository remediation and authorized CI. The report's live owner checks remain deferred.

| Findings | Status | PR and evidence |
| --- | --- | --- |
| F-001, F-062 | Merged | [#106](https://github.com/Onolys/onolys/pull/106) · `56cca4b5`. Creator-scoped eval input and run access, explicit sharing, and private response/cache controls. |
| F-002, F-003 | Merged | [#108](https://github.com/Onolys/onolys/pull/108) · `2817694f`. Privileged preview deployment, cleanup and runtime declarations were retired. See the [boundary review](../../fix-audit-preview-boundary-20261201/README.md). |
| F-078, F-147, F-148 | Merged | [#109](https://github.com/Onolys/onolys/pull/109) · `fb468c9a`. Updated YAML lock, local environment exclusions and required advisory scans. |
| F-061, F-076 | Merged | [#110](https://github.com/Onolys/onolys/pull/110) · `ea3e3c29`. Bounded request bodies before route processing and kept multipart bounds. |
| F-058 | Merged | [#111](https://github.com/Onolys/onolys/pull/111) · `a3e43a85`. Restricted release identities and checked eval index readiness before rollout. |
| F-077 | Merged | [#112](https://github.com/Onolys/onolys/pull/112) · `ba18b487`. Reused log privacy filters for the eval API and worker. |
| F-080, F-149, F-150 | Merged | [#113](https://github.com/Onolys/onolys/pull/113) · `aae1c3d8`. Scoped runtime Auth and signing roles and declared internal worker ingress. Effective cloud behavior is an owner check. |
| F-087 | Merged | [#114](https://github.com/Onolys/onolys/pull/114) · `329e07d4`. Production builds require a designated public support address. |
| F-059 | Merged | [#115](https://github.com/Onolys/onolys/pull/115) · `80e2aebf`. Unprivileged Hosting builds feed checked artifacts to scoped protected publishers. |
| F-151 | Merged | [#117](https://github.com/Onolys/onolys/pull/117) · `2dcbbd0e`. Runtime secret references use explicit versions. Effective versions and rollover are owner checks. |
| F-152 | Merged | [#116](https://github.com/Onolys/onolys/pull/116) · `4a8951f9`. All three required checks passed on `18e91e27`. Product image archive, exact-image smoke and scan took 56 s, 34 s and 35 s. Eval image checks took 92 s. The product CI gate started after 193.1 s and ran for 10 s. The scans found zero high or critical advisories with published fixes. |
| F-163 | Merged | [#119](https://github.com/Onolys/onolys/pull/119) · `abbf0e83`. The relay verifies Firebase credentials before WebSocket upgrade. Source review and all three required checks passed on `b67ad2a1`. Live voice capacity remains an owner check. |
| F-079 | Merged | [#121](https://github.com/Onolys/onolys/pull/121) · `d38e1409`. External workflow and composite actions use full vendor commit SHAs, with weekly Dependabot updates. Review verified 17 distinct vendor release pins and parsed 16 manifests. All three required checks passed on `f5182d85`. |

Audit baseline [#105](https://github.com/Onolys/onolys/pull/105) merged as `0a185638`. Related CI changes include offline mobile Auth startup [#107](https://github.com/Onolys/onolys/pull/107) at `83e6d573` and Lychee download handling [#118](https://github.com/Onolys/onolys/pull/118) at `869e9728`. F-063 remains open in stage 04. F-064 closed early in [#106](https://github.com/Onolys/onolys/pull/106) at `56cca4b5`. The shipped head `47ad6cd3` passed the 499-run emulator check with a 391,059-byte overview, 7.735 s cold and 2.188 s warm. [Scale CI job](https://github.com/Onolys/onolys/actions/runs/46591221119/job/142449479343).

All 20 stage 01 security findings have merged fixes. [Stage 02](02-dead-compatibility/TASKS.md) starts with D01 and D07 as independent PRs.
