# Eval MITI run and Compare contracts

[D08](../docs-repo-merge-20261130-2045/06-audit/02-dead-compatibility/TASKS.md#d08--eval-miti-endpoint-and-run-display) closes F-091, F-092 and F-180 when its PR merges with passing CI.

- Launch, dataset catalog and history use the MITI evaluation IDs directly. The MITI Compare YAML still covers all five evaluations and preserves its overview, deep-dive and analysis tabs. Compare uses the existing session-set identity check.
- History combines private runs and shared reference runs in cursor order. Its Firestore composites use owner UID or sharing state plus the creation timestamp. The release readiness check keeps inspecting the configured indexes. History errors appear with a retry that loads history directly.
- Compare responses require session display labels. Run details expose the current combo, repeat and error fields for every unit. Compare navigation manages the current URL keys.
- Dataset manifests drop their redundant MITI selector. Before an authorized eval deployment, publish updated resolved `manifest.json` objects to the eval dataset bucket with the current CLI. These metadata edits keep the existing session IDs, transcripts and labels.

The [tests-first eval run](https://github.com/Onolys/onolys/actions/runs/46600242291) confirmed that the previous backend rejects the new launch request as missing a field, history calls the options route after a failed lookup, and the Compare client accepts a response without session labels. The candidate uses the existing synthetic unit and emulator gates.

The first implementation CI run identified the report family ID still used by Compare routes and fixtures that omitted required labels or used the wrong retry button. The follow-up keeps the report family ID and corrects those fixtures.
