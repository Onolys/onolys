---
status: done
summary: Task 7a extracts identical emulator prerequisites into one composite action for four CI jobs; real-stack CI wiring remains pending.
date: 2026-11-29
---
# Code Run — 08 Task 7a: shared emulator setup

Branch: `refactor/revamp`. Comparison base: `3a87461a`. Scope: the independent setup extraction from Task 7 (R5), before Task 6 finishes. The Task 7 status stays unchanged.

## Changes

- Added `.github/actions/setup-emulators/action.yml`: existing Temurin Java 21, `actions/setup-java@v4`, `actions/cache@v4`, Firebase cache paths/key, cache-miss install and PATH append. Composite run steps specify the required `shell: bash`.
- Replaced setup blocks in `api-emulator`, `api-rules`, `web`, and `web-e2e`. Every caller retains its existing `FIREBASE_TOOLS_VERSION: 15.37.0` job env and Node 22 setup; the action reads that existing env without new inputs or outputs.
- Moved Java after Node in the two API jobs so Node is ready before the composite. Other setup and execution steps retain their order.

## Verification

`python3 /tmp/onolys-t7a-structure.py` failed before implementation with `AssertionError: shared setup-emulators action is missing`. After implementation:

```text
PASS: four callers expand to identical setup and workflow structure; existing env pins/cache/commands/conditions preserved
PASS: composite uses existing Java/cache majors, bash shell, zero new inputs/outputs; setup-node precedes every call
```

The check compares the full parsed CI workflow to the base, expanding the action at each caller and accounting only for the explicit Java/Node reorder. It proves unchanged job metadata, triggers, permissions, conditions, version env, Firebase config paths, test commands/markers, artifact definitions, timeouts and required-gate logic. Reproduce with the script below (PyYAML 6.0.1):

```python
from copy import deepcopy
from pathlib import Path
import subprocess
import yaml

repo = Path('/root/projects/onolys/onolys/.worktrees/refactor/revamp')
before = yaml.safe_load(subprocess.check_output(['git', 'show', '3a87461a:.github/workflows/ci.yml'], cwd=repo, text=True))
after = yaml.safe_load((repo / '.github/workflows/ci.yml').read_text())
action_path = repo / '.github/actions/setup-emulators/action.yml'
assert action_path.exists(), 'shared setup-emulators action is missing'
action = yaml.safe_load(action_path.read_text())
assert action['runs']['using'] == 'composite'
assert not action.get('inputs') and not action.get('outputs')
shared = action['runs']['steps']
expected = deepcopy(before['jobs']['web']['steps'][2:6])
for step in expected:
    if 'run' in step:
        step['shell'] = 'bash'
assert shared == expected, 'composite setup differs from current Java/cache/install/PATH contract'
expanded = deepcopy(after)
for name in ('api-emulator', 'api-rules', 'web', 'web-e2e'):
    steps = expanded['jobs'][name]['steps']
    calls = [i for i, step in enumerate(steps) if step.get('uses') == './.github/actions/setup-emulators']
    assert len(calls) == 1, f'{name} must call shared setup once'
    index = calls[0]
    assert steps[index - 1]['uses'] == 'actions/setup-node@v4', f'{name} needs Node before composite'
    replacement = deepcopy(shared)
    for step in replacement:
        step.pop('shell', None)
    steps[index:index + 1] = replacement
    old_steps = before['jobs'][name]['steps']
    if name in ('api-emulator', 'api-rules'):
        java = next(i for i, step in enumerate(old_steps) if step.get('uses') == 'actions/setup-java@v4')
        old_steps[java:java + 2] = [old_steps[java + 1], old_steps[java]]
assert expanded == before, 'workflow semantics changed beyond extraction and required Java/Node reordering'
print('PASS: four callers expand to identical setup and workflow structure; existing env pins/cache/commands/conditions preserved')
print('PASS: composite uses existing Java/cache majors, bash shell, zero new inputs/outputs; setup-node precedes every call')
```

`/root/.local/bin/actionlint .github/workflows/ci.yml` and `/root/.local/bin/actionlint` both exited 0 with no diagnostics (installed actionlint 1.7.12; repository CI remains pinned to 1.7.7). `git diff --check` exited 0. No nightly, preview or deploy workflow edits.

## Boundaries and remaining work

No browser/emulator start, package install, provider call, network command, push, PR, tag, new branch/worktree or delegation was used. Existing visual-spec work and the unrelated untracked Firebase debug log were preserved and excluded from the commit.

Cache-hit/miss execution and hosted CI performance were not exercised locally; this is structural and lint evidence only. The action retains the existing cache-hit condition and always appends the Firebase bin directory. Callers must keep setting `FIREBASE_TOOLS_VERSION` and set up Node before invoking it. The four current callers do so.

Task 7b still owns real-stack `web-e2e`/nightly wiring after Task 6, API-change selection, PR smoke/main/nightly coverage, and hosted timing evidence. This extraction does not claim Task 7 acceptance or a five-minute job budget. No owner-only action is required for this subset.
