---
status: draft
summary: Work deferred out of the revamp, to do later as separate PRs (Jev and per-volley/per-global calls first).
date: 2026-11-28
---

# Revamp follow-ups (after the revamp lands)

Work deliberately left out of the revamp; each item is a separate PR later. Owner-only cloud/account items live in [owner-follow-ups.md](owner-follow-ups.md). Items deferred to another revamp sub-project are not here.

## 1. Jev and per-volley / per-global calls

Decision: deferred, separate PR ([README.md:72](README.md), [brainstorm.md:284](brainstorm.md)).

Background ([brainstorm.md:284](brainstorm.md) onward; agent research from vendor/secondary pages, nothing run):
- Jev = likely TypeSafe's [Jev](https://openrouter.ai/docs/cookbook/evaluate-and-optimize/jev-classification.md) (`typesafe/jev-1.13`, alpha, on OpenRouter). ~85% confident it is the right one; awaiting owner confirmation.
- Non-generative classifier: returns probabilities per option (`choice`) or per yes/no.
- Vendor claims, unverified: $0.042 per 1M input tokens, 400 requests in 8.6 s, ~67% accuracy on its own datasets.
- Recommendation: use Jev as a cheap checker of which codes each volley has, not as the coder. Test per-volley and per-global calls as eval A/Bs first.

| Variant | Calls per 20-min session | Gain | Cost | Verdict |
| --- | --- | --- | --- | --- |
| One call per volley | ~60-120 vs 3-5 (estimate) | full attention per volley; per-volley retry | ~40-80 s at concurrency 8 vs ~10-25 s | A/B; also try batch = 5 |
| One call per global | 4 vs 1 | one definition per call | globals are a holistic judgment (manual section D); cross-dimension calibration lost | A/B; also try Technical / Relational pairs |

Items:
- [ ] Owner confirms Jev is the intended model (TypeSafe `jev-1.13`). Source: [brainstorm.md:289](brainstorm.md).
- [ ] Measure Jev's per-slot agreement with human coders offline before any pipeline use. Source: [brainstorm.md:301](brainstorm.md).
- [ ] Prototype Jev as checker: 8 yes/no questions per volley ("contains a CR?"); give correct per-volley counts, no boundaries, no line evidence; flag volleys where the LLM coder disagrees. Source: [brainstorm.md:299-301](brainstorm.md).
- [ ] Eval A/B: one call per volley vs current 25-volley batches (also batch = 5); watch latency (~40-80 s) and cost. Source: [brainstorm.md:295](brainstorm.md).
- [ ] Eval A/B: one call per global vs the single 4-globals call (also Technical / Relational pairs); watch lost cross-dimension calibration. Source: [brainstorm.md:296](brainstorm.md).
- [ ] Verify the vendor claims (price, latency, accuracy); none were run. Source: [brainstorm.md:291-293](brainstorm.md).
- [ ] Per-slot eval metrics, needed to judge the above (also listed in [10-eval-libraries/PRD.md:118](10-eval-libraries/PRD.md)). Source: [README.md:72](README.md).
- [ ] Measure true volleys-per-session by running `prepare.py` on real eval sessions (sizes the per-volley call count). Source: [brainstorm.md](brainstorm.md) "Decisions and open questions" last bullet.
- [ ] Optional reading: [AutoMISC](https://aclanthology.org/2025.nlpai4health-main.4), [behavioural decomposition for MITI](https://neurips.cc/virtual/2026/177190) (abstracts only so far). Source: [brainstorm.md:305](brainstorm.md).

## 2. Engine behaviour follow-ups (05)

- [ ] Numbered clinician units instead of quotes: `segment.units` writes `u1..uN` over selected clinician turns (split after `.` `?` `!`, at `;` `-` `:`, tiling each turn); model returns `{units, code, rationale}`; shared `map_units` verifies ids (exist, in volley, contiguous, one turn, unused) and applies the 20% drop rule. Revisit once the rest of 05 is in. Source: [05-engine-behaviour/PRD.md:102](05-engine-behaviour/PRD.md), Follow-ups section (~:111).
- [ ] Coded-question break. Source: [05-engine-behaviour/PRD.md:109](05-engine-behaviour/PRD.md).
- [ ] Unit ids for globals evidence. Source: [05-engine-behaviour/PRD.md:109](05-engine-behaviour/PRD.md).
- [ ] Non-English support (English only for now). Source: [05-engine-behaviour/PRD.md:109](05-engine-behaviour/PRD.md).

## 3. Eval follow-ups (10)

Source for all: [10-eval-libraries/PRD.md:118](10-eval-libraries/PRD.md).

- [ ] Per-slot metrics (see section 1).
- [ ] Per-volley / per-global experiments and Jev (see section 1).
- [ ] Trim staging/prod branches from the eval Terraform module (03 copies it untrimmed; see also [03-eval-split/PRD.md:108](03-eval-split/PRD.md)).
- [ ] Converters mapping for new datasets.

## 4. Docs and infra deferred by the docs freeze

- [ ] Rule 13: `architecture.md` and ADR fold-in. Source: [00-rules-file/PRD.md:92](00-rules-file/PRD.md).
- [ ] Optional lint greps for rules 9, 10, 12. Source: [00-rules-file/PRD.md:93](00-rules-file/PRD.md).
- [ ] Fix stale `engines/...` paths in `docs/`. Source: [04-engine-package/PRD.md:176](04-engine-package/PRD.md).
- [ ] Rewrite `docs/testing/local-setup.md`. Source: [06-api-by-feature/PRD.md:143](06-api-by-feature/PRD.md).
- [ ] Merge `voice/` down to 2 files. Source: [06-api-by-feature/PRD.md:143](06-api-by-feature/PRD.md).
- [ ] Rewrite stale eval docs and rename `EVAL_*` vars. Source: [03-eval-split/PRD.md:108](03-eval-split/PRD.md).
- [ ] Move deploy-prod `resolve` off `deployer_staging` (needs a read-only identity in the staging project). Source: [09-infra-per-env/PRD.md:122](09-infra-per-env/PRD.md).
- [ ] WIF/IAM convergence. Source: [09-infra-per-env/PRD.md:122](09-infra-per-env/PRD.md).
- [ ] Replace `git_sha`/`llm_*` Terraform ownership. Source: [09-infra-per-env/PRD.md:122](09-infra-per-env/PRD.md).
