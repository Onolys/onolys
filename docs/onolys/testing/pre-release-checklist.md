# Product pre-release checklist

**Audience:** release operators and maintainers.

1. Confirm the relevant gates passed for the exact commit. Check the [product workflow](../../../.github/workflows/prod-ci.yml) for API, engine, browser, emulator, rules, image and Terraform results. Check [repository CI](../../../.github/workflows/repo-checks.yml) separately.
2. Review product contract and fixture results when changing request shapes, report output or prompts. Use the [API contracts guide](../../contracts/) and [engine guide](../../../onolys/engine/README.md).
3. When the owner authorizes live staging verification, use role-play or de-identified input. Verify sign-in, recording or transcript input, clinician detection, report readiness, and the report’s evidence links. Inspect the request and run events for failures. [Logging guide](../implementation/logging-and-phi.md)
4. Verify the deployed revision and its matching configuration before a release. Use the [staging workflow](../../../.github/workflows/prod-deploy-staging.yml), [production workflow](../../../.github/workflows/prod-deploy-prod.yml) and [infrastructure reference](../reference/infra.md) for admission, approval and rollback behavior.
5. When a provider change warrants a live check, use the owner-approved route configuration and review quality, cost and latency. [Product latency checks](latency.md)

Pull request browser CI exercises the local API and emulators with synthetic data. Review its artifacts from the workflow run. [Browser tests guide](../../../onolys/web/tests/e2e/README.md)
