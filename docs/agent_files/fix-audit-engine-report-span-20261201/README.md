# D03 engine report and coded spans

| Finding | Change | Checks |
| --- | --- | --- |
| [F-067](../chore-audit-20261201-0350/report.md#finding-f-067) | Keep one report builder and remove clinician comparisons, reasons-audit output, legacy report fixtures and warning codes. Release engine v0.9.0 and regenerate the report contract and web types. | Fixture playback and schema validation cover MITI scores, checked transcript evidence, classifier data, tips and method. |
| [F-070](../chore-audit-20261201-0350/report.md#finding-f-070) | Drop random-window mode and request/span seeds. Preserve the whole-session default and explicit turn-index and millisecond bounds. | Engine and API tests cover whole-session coding and both explicit span forms. The eval cell worker builds the same seed-free request. |
| [F-083](../chore-audit-20261201-0350/report.md#finding-f-083) | Render the global reason followed by links from its structured evidence. | Report tests reorder turns, follow evidence to the numbered row and omit unknown turn IDs. |
| [F-174](../chore-audit-20261201-0350/report.md#finding-f-174) | Remove the schema-major banner, the legacy browser event assignment and redundant tip guards. | Upload and interview tests cover the retained unload guards. The browser interview journey checks a native reload prompt and continued recording after dismissal. Current browser jobs use Chromium and run Firefox and WebKit nightly. [HTML Standard](https://html.spec.whatwg.org/dev/browsing-the-web.html#unloading-documents). |

The MITI and one-shot golden generators replayed the recorded fixtures offline. Nine report fixtures and the MITI result validate against their generated schemas and typed models. Ruff, API import contracts, repo import direction, public contract freshness, the lockfile check, product web typecheck and whitespace checks passed. Product web lint reported an existing hook warning in the sign-in screen. GitHub CI covers test suites.
