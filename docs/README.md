# Onolys documentation

**Audience:** clinicians, contributors, and coding agents.

Onolys helps clinicians and counselors review motivational interviewing sessions against MITI 4.2.1. It accepts a recording or prepared transcript, and you can also record an AI practice interview. The report shows behavior counts, global ratings, and summary scores with transcript evidence, then offers basic tips for the next session based on the change goal. [Mission and scope](mission.md)

## How a session flows

The [product architecture diagram](architecture.md#product) shows the recording and transcript paths through the same coding workflow.

1. Enter a change goal and upload a recording or prepared transcript, or complete an AI practice interview.
2. Onolys validates and transcribes recordings. With a prepared transcript, it can use the supplied speaker labels directly.
3. Onolys detects which speaker is the clinician. You are not asked to confirm it.
4. Once the transcript and saved goal are ready, the API queues the first coding run. The monthly allowance was charged when the recording or transcript was submitted ([Usage](onolys/concepts/usage.md)). [First-run queueing](../onolys/api/src/onolys_api/pipeline/start.py) · [Session page](../onolys/web/src/features/session/SessionPage.tsx)
5. The worker runs the MITI engine to prepare and segment the transcript, assign codes and ratings, compute scores, and assemble the report with tips.
6. The worker publishes the report, and the web app opens it when it is ready.

## Where each part lives

| Part | Source folder | Guide |
| --- | --- | --- |
| Web app | [`onolys/web/`](../onolys/web/) | [Product architecture](architecture.md#product) |
| API and worker | [`onolys/api/`](../onolys/api/) | [Product API](onolys/reference/public-api.md) |
| MITI engine | [`onolys/engine/`](../onolys/engine/) | [Engine internals](onolys/implementation/engine-internals.md) |
| Product infrastructure | [`onolys/infra/`](../onolys/infra/) | [Product infrastructure](onolys/reference/infra.md) |
| Eval web app | [`eval/web/`](../eval/web/) | [Evaluation site](eval/reference/eval-site.md) |
| Eval backend | [`eval/backend/`](../eval/backend/) | [Evaluation backend API](eval/reference/backend-api.md) |
| Eval CLI and metrics | [`eval/core/`](../eval/core/) | [How eval calculates metrics](eval/concepts/metrics.md) |
| Eval datasets and fixtures | [`eval/datasets/`](../eval/datasets/) and [`eval/fixtures/`](../eval/fixtures/) | [Evaluation dataset reference](eval/reference/eval-datasets.md) |
| Eval infrastructure | [`eval/infra/`](../eval/infra/) | [Eval infrastructure](eval/implementation/eval-infrastructure.md) |

## I want to…

- **Use Onolys.** Follow a session from the recording to the evidence and tips in [How a session is coded](onolys/concepts/how-a-session-is-coded.md).
- **Contribute.** Set up the [local product environment](onolys/testing/local-setup.md) or [run the app and eval on local code](local-run.md), read the [contributor rules](rules/README.md), and find the [branch planning and review artifacts](agent_files/).
- **Operate.** Read the [release flow](onolys/implementation/release-flow.md), then find common fixes in [Troubleshooting](troubleshooting.md).
- **Evaluate.** Start with [What eval measures](eval/concepts/what-eval-measures.md) and follow the [evaluation site guide](eval/reference/eval-site.md) to launch and compare runs.

## Documentation index

### Shared pages

- [Architecture](architecture.md) shows how the product and eval site use the same engine.
- [Future work](futures.md) records ideas for deployment access and feature flags.
- [Glossary](glossary.md) defines product, MITI, engine, eval, and operations terms.
- [Local run](local-run.md) runs the app and eval site on local code with real keys, by launcher or by hand.
- [Mission and scope](mission.md) defines what Onolys codes and describes the report's limits.
- [Troubleshooting](troubleshooting.md) covers local setup, stuck or failed sessions, CI and deploys, and eval.

### Product

- [Product documentation](onolys/README.md) routes readers to product concepts, implementation, reference, and testing.

#### Product concepts

- [Product concepts index](onolys/concepts/README.md) lists the guides to coding and sessions.
- [How a session is coded](onolys/concepts/how-a-session-is-coded.md) follows the input through codes, scores, evidence, and tips.
- [MITI protocol and allowed pipelines](onolys/concepts/miti-protocol-and-allowed-pipelines.md) explains how evaluations apply the protocol and pair segmentation with coding.
- [Reflection judge](onolys/concepts/reflection-judge.md) explains how the engine reviews simple and complex reflection labels.
- [Session lifecycle](onolys/concepts/session-lifecycle.md) maps session states, cancellation, and deletion.
- [Usage](onolys/concepts/usage.md) explains the monthly allowance: when a unit is taken, caps, and when it is refunded.
- [Change goal and rating card](onolys/concepts/user-rating.md) explains how Onolys uses the change goal and stores the rating card.

#### Product implementation

- [Product implementation index](onolys/implementation/README.md) lists guides to internals and releases.
- [Container images](onolys/implementation/container-images.md) covers image pins, runtime contents, and candidate checks.
- [Engine internals](onolys/implementation/engine-internals.md) maps engine configuration and implementation and explains how to add steps and evaluations.
- [Model client](onolys/implementation/llm-client.md) covers routing, presets, structured calls, retries, caching, and fixture replay.
- [Logs and sensitive data](onolys/implementation/logging-and-phi.md) explains how logs correlate events and filter sensitive details.
- [Release flow](onolys/implementation/release-flow.md) follows PR checks, staging deployments, production promotion, and eval releases.
- [Web analytics](onolys/implementation/web-analytics.md) covers event tracking, consent, and page data sent by the product web app.

#### Product reference

- [Product reference index](onolys/reference/README.md) lists interface, configuration, and infrastructure references.
- [Product configuration](onolys/reference/configuration.md) lists runtime settings and where to configure them.
- [Product infrastructure](onolys/reference/infra.md) maps environments, services, Terraform, scaling, secrets, login, alerts, and Firebase files.
- [Cost report](onolys/reference/cost-report.md) explains the read-only script that reports real cloud cost per session, user and month.
- [Data model](onolys/reference/data-model.md) explains the Firestore collections, the session bucket layout, and the upload flow.
- [Product API](onolys/reference/public-api.md) covers authentication, endpoints, and how clients follow session progress.
- [Transcript format](onolys/reference/transcript-format.md) describes speakers, turns, and timestamps.
- [Error codes](onolys/reference/error-codes.md) lists every public error code with its message, whether the monthly unit is refunded, and when it happens.
- [Report warnings](onolys/reference/warnings.md) explains warnings about input quality and the resulting codes.
- [Email action links](onolys/reference/web-email-actions.md) explains how the web app handles email verification and password resets.

#### Product testing

- [Product testing index](onolys/testing/README.md) lists setup, testing, and release verification guides.
- [Product latency checks](onolys/testing/latency.md) shows how to measure session processing time.
- [Local setup](onolys/testing/local-setup.md) explains how to run the product and emulators on a development machine.
- [Product pre-release checklist](onolys/testing/pre-release-checklist.md) lists what to verify before release.
- [Running product tests](onolys/testing/running-tests.md) describes the test suites and how to run them.

### Eval

- [Eval documentation](eval/README.md) routes readers to eval concepts, implementation, and reference.

#### Eval concepts

- [Eval concepts index](eval/concepts/README.md) lists the guides to launches, datasets, comparisons, and metrics.
- [Model combos, launches and runs](eval/concepts/combos-and-runs.md) explains model choices, repeats, and the work each cell does.
- [Compare finished eval runs](eval/concepts/compare.md) explains when runs can be compared and what their results show.
- [Dataset labels](eval/concepts/datasets.md) explains how human reference labels affect comparisons.
- [How eval calculates metrics](eval/concepts/metrics.md) explains what scores measure and which inputs they require.
- [What eval measures](eval/concepts/what-eval-measures.md) follows a launch through input pinning, execution, saved outputs, and comparison.

#### Eval implementation

- [Eval implementation index](eval/implementation/README.md) lists the eval infrastructure guide.
- [Eval infrastructure](eval/implementation/eval-infrastructure.md) covers services, data stores, access, deployment, and checks.

#### Eval reference

- [Eval reference index](eval/reference/README.md) lists the evaluation site, backend, and dataset references.
- [Evaluation backend API](eval/reference/backend-api.md) describes authentication and the API for eval inputs, runs, and comparisons.
- [Evaluation dataset reference](eval/reference/eval-datasets.md) lists datasets and the labels available for each.
- [Evaluation site](eval/reference/eval-site.md) describes the screens for launching runs, reviewing results, and comparing outputs.

### API contracts

- [Product API contracts](contracts/README.md) points to generated schemas for requests, responses, errors, spans, and evidence.

### Contributor rules

- [Rules for contributors](rules/README.md) lists the repository rules and when to read them.
- [Coding rules](rules/coding-rules.md) set conventions for making changes to the code.
- [Core rules](rules/core-rules.md) govern changes to the engine, protocol, and datasets.
- [Frontend design rules](rules/design-rules.md) govern the product and eval interfaces.
- [Docs rules](rules/docs-rules.md) govern documentation placement, verification, and maintenance.
- [Analytics rules](rules/analytics-rules.md) govern the analytics a product web feature must add and the privacy limits on them.
- [Infra rules](rules/infra-rules.md) govern CI, workflows, infrastructure, and test execution.
