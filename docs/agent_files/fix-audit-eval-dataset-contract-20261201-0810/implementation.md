# Eval gold format and dataset commands

[D10](../docs-repo-merge-20261130-2045/06-audit/02-dead-compatibility/TASKS.md#d10--eval-dataset-formats-and-cli) closes F-088, F-089 and F-178 when its PR merges with passing CI.

- Full and partial Gold now serialize the same metadata keys. Undefined metadata is explicit null. The offline fixture update added null values in ten synthetic converter files and regenerated the nine shared Compare scenarios. Every preexisting field and session ID retained its value.
- Eval runs start in the eval site. The dataset CLI supports fetch, convert and upload with the existing cache and conversion options.
- Dataset manifests use human or auto-captions origins. All nine tracked manifests already use those values when they set an origin. The eval backend and site share that contract.

The [tests-first eval run](https://github.com/Onolys/onolys/actions/runs/46604198129) failed on the extra CLI command and the missing nullable Gold metadata. Eval CI verifies the surviving command paths, converter fixtures, manifests and Compare behavior with synthetic data.

Before an authorized deployment, re-convert and publish the datasets for the current manifest and Gold formats. Gold files that acquire explicit nulls get new content fingerprints even though their labels retain the same values. For example, the synthetic CASAA `clean.gold.json` changed from `590ab769d98e8d92033b03d0d5471988b2ee28330ae41b372647d8b596f07ed2` to `7204085145c4aade0d35b4b8e4b4a114ec36b6849d9e3988f788bb0bd322ec8f`. No datasets were republished in this change.
