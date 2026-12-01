# fix/audit-dup-terraform (U07: F-013, F-033)

| Finding | Change | Checks |
|---|---|---|
| F-013 data plane | New `onolys/infra/modules/runtime-core` (Firestore, audio bucket, queue, sweep job, 3 service accounts, data IAM, TTL, Speech agent). Prod and eval call it; eval passes env `eval`, its database id, the extra CORS header and a prefix-limited Speech grant. | `terraform fmt/validate/test` in `onolys/infra` (16) and `eval/infra/isolated-environment` (8) |
| F-013 secrets | New `runtime-secrets` (HMAC and provider shells, accessor grants). Resend and eval allowlist shells stay with their callers. | same |
| F-013 deployer | New `deployer-access` (run.developer, act-as, `firebaseProjectGet` role, project roles, index admin). Registry and WIF stay in each root. | same |
| F-013 state | `moved` blocks for every relocated address (prod env, eval env, both deployers, signed-url module). Script check: every removed resource has a `moved` from. | scripted old vs new address diff |
| F-033 Hosting | Eval Hosting policy derived from the `app` entry of `onolys/web/firebase.json` in `scripts/ci/hosting_release.py` (`eval_policy`); eval overrides only CSP `connect-src` and drops `media-src`. Output verified byte-equal to the old eval entry. | `test_hosting_release.py` (new exact-CSP test) |
| F-033 relocation | `eval/firebase.json`, `.firebaserc`, rules, indexes moved to `eval/firebase/`; `firebase.json` keeps only Firestore and emulators. Workflows, tests, docs, path filters updated. | `test_path_filters.cjs` (39 cases), `eval/scripts/ci` pytest, config test asserts emulators equal product and deny-all rules |

Defaults taken
- Eval keeps its own copy of the 14-line emulator block (Firebase has no include); a test enforces it equals `onolys/firebase/firebase.json`.
- Module outputs expose resource objects (`database`, `sweep_job`, `grants`) because `terraform test` cannot read nested-module resources.
- `datastore_user` lost its explicit `depends_on`; the condition expression references the database resource, so the dependency is implicit. Sweep job ordering after the worker invoker grant uses a `precondition` on the grant id.
- Eval web Auth tests now read `eval/firebase/firebase.json`; `eval-web` filter keeps that file.

Owner before a real apply
- Run `terraform plan` in `onolys/infra` (staging, prod) and `eval/infra/isolated-environment` against live state; expect only "has moved" lines and no create/destroy. Not run here (no state or cloud access).
- Eval Hosting deploy: confirm the next release's generated `firebase.json` (eval-hosting) shows the expected CSP.
