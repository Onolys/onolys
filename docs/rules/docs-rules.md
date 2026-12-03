# Docs rules

**Audience:** contributors and coding agents.

Apply to every page under `docs/` except `docs/agent_files/`. Read before writing or changing docs. Numbers are stable; PRDs and reviews cite "rule N".

Enforcement: reviewer reads these rules against the diff. Rule 8 is also checked in CI. **Block** = must be fixed; **Flag** = raise it.

1. **One `docs/` tree.** (Block)
   - Do: keep all docs in `docs/`: `onolys/` for the product, `eval/` for the eval site, shared pages at the top (`mission.md`, `architecture.md`) and `rules/`.
   - Don't: add a `docs/` folder inside `onolys/` or `eval/`.
2. **Verify every claim against code.** (Block)
   - Do: read the code, config or run the command, then write. Example: check the default in `constants.py` before writing "the limit is 50".
   - Don't: write from memory or from an older page.
3. **No version history.** (Block)
   - Do: describe how the system works now.
   - Don't: write "formerly", "added in", "was renamed", or changelogs in a page. History lives in git and `docs/agent_files/`.
4. **Plain tone, examples first.** (Flag)
   - Do: short sentences, everyday words. Show the example, then explain it.
   - Don't: use jargon without a one-line definition.
5. **Every page has an Audience line.** (Flag)
   - Do: put `Audience: <who reads this>` under the title. Example: `Audience: maintainers and coding agents`.
   - Don't: leave the reader guessing.
6. **Diagrams are Mermaid flowcharts, about 10 nodes max.** (Flag)
   - Do: use a plain `flowchart`. If it needs more nodes, split it or use a table.
   - Don't: use images, or other Mermaid types.
7. **Every folder README lists its files.** (Flag)
   - Do: list each file in the folder with one line on what it covers.
   - Don't: add or delete a page without updating that README.
8. **Links are checked in CI.** (Block)
   - Do: use relative links to real files. Fix a broken link in the same PR.
   - Don't: merge with a failing link check.
9. **Update docs in the same PR as the code.** (Block)
   - Do: update affected paths, pipeline descriptions, and diagrams in the same PR as the change they describe.
10. **Index every page and cite each diagram's source.** (Block)
   - Do: list every other page in [`docs/README.md`](../README.md). Put a `Source:` line immediately after each Mermaid block and link to the code or config files the diagram reflects.
   - In review, compare the index with the tracked pages and check each affected diagram against its cited files.
