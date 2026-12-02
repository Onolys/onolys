# Core rules

**Audience:** contributors and coding agents.

Apply to every change in this repo. Read before changing engine code, protocol, or dataset items. Numbers are stable; PRDs and reviews cite "rule N".

Enforcement: no CI check. The reviewer reads these rules against the diff.

1. **Engine or protocol change bumps the engine version and the changelog, in the same PR.**
   - Do: for any change to engine code or protocol (MITI rules, prompts), bump the `pyproject` minor, add a new `## engine-vN` heading in `onolys/engine/src/onolys_engine/CHANGELOG.md`, and add an `[Engine]` or `[Protocol]` line. Every engine version bump also relocks the root `uv.lock` (the `onolys-engine` workspace member version) in that PR. Eval uses the engine by local path, so the root `uv.lock` is the only lock.
   - Why: the engine version is how a run or report is traced to the behavior that produced it. A change without a bump makes results from different behavior look identical, and a stale lock makes the installed version disagree with the declared one.

2. **Changing a dataset item's human labels or transcript gives that item a new id.**
   - Do: assign a new id to the item whenever its human labels or transcript change.
   - Why: scores and comparisons are keyed by item id. Reusing an id after the gold data changed silently mixes results measured against different ground truth.

3. **The engine runs independently of the product API and eval.**
   - Keep the engine installable and usable on its own. Publish shared limits, types, and messages through the engine's public interface so the API and eval use the same definitions. See [coding rule 20](coding-rules.md).

4. **Configuration files and their loaders name each other.**
   - Start each YAML file loaded from engine configuration, `onolys/infra/` or eval reports with a comment naming the loader and the type it loads into. Name the YAML file in the loader's docstring.
   - Name shipped JSON configuration files in their loader docstrings.
