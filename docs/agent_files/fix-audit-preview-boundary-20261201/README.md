# PR preview boundary review

Audience: maintainers and coding agents.

This branch addresses F-002 and F-003 from the [December 1 audit](../chore-audit-20261201-0350/report.md#finding-f-002). Retire the privileged PR preview and cleanup workflows, remove their IAM and runtime configuration, and publish browser evidence through the existing Playwright smoke job.

## Review

- The browser job checks out the CI candidate with credential persistence disabled. The workflow gives it read-only repository permissions and supplies no cloud credentials. The demo Firebase project and loopback endpoints keep Auth, Firestore and blob operations on the runner. The API uses stub providers.
- The smoke job exercises email sign-up and verification, Settings, sample and synthetic session reports, CSP, and the mobile coded transcript dialog. The artifact supplies static review evidence. Interactive inspection uses the local emulator stack. Hosting rewrites and provider behavior remain staging acceptance tasks.
- The staging API deploy still selects the API service mode, real adapters, staging CORS and app origin, CPU throttling and an explicitly named traffic revision. Its Terraform plan test checks that federation requires the main branch and that the deployer binds to the corresponding pool. Real staging and production modes reject the combined runtime.
- The reference scan found no callers still using the removed preview target, scripts, outputs or runtime setting. Local static checks passed for actionlint, Terraform formatting, Ruff, changed Playwright files, repository config and the PR provider-key guard. CI runs the functional and mocked Terraform tests.

## Owner follow-up

The GitHub preview, preview cleanup, staging deployment and eval deployment workflows were disabled before this PR. The applied staging IAM persists until an operator deprovisions it. Remove the federation provider, pool, preview service account and grants through staging Terraform after reviewing the plan. Inspect the staging service template, retire obsolete revisions, tags, Hosting channels and authorized Auth domains, and remove the preview identity variables. Cloud verification and deployment are deferred.
