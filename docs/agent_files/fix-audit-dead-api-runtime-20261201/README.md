# D02 product API runtime helpers

| Finding | Change | Checks |
| --- | --- | --- |
| [F-135](../chore-audit-20261201-0350/report.md#finding-f-135) | Remove the unused per-logger marks from the shared logging setup. Keep the marker that identifies the single structured root handler. | Repeated voice app startup checks that exactly one marked handler is installed. Existing privacy tests exercise API, provider and worker logging. |
| [F-136](../chore-audit-20261201-0350/report.md#finding-f-136) | Use the constants for audio check outcomes, the stub hint and the existing STT poll cap. Remove the duplicate status and scenario field constants. | The API tests check the stored status fields, public scenario projection and audio check logs. |
| [F-137](../chore-audit-20261201-0350/report.md#finding-f-137) | Remove unused blob moves, task and error helpers, the relay stop exception, the input rate constant, the STT local-file callback, unused user fields and usage aliases. Move the STT test helper to the test suite. Use the production reserve and release operations in tests. Remove the retired `google_chirp` alias in the product registry and the corresponding eval locale branch and fixture. | Existing CI exercises signed upload, voice admission and reconnect, canonical FLAC, real task dispatch with emulator inputs, fixture STT, Google adapter option handling, and usage reservations. |

Ruff, the product API import contracts, the repo import-direction check, OpenAPI and public contract freshness, and the diff whitespace check passed locally. GitHub CI covers the emulator and browser tests.

D01 [#128](https://github.com/Onolys/onolys/pull/128) merged as `d55140ba` after the Lychee download fix [#129](https://github.com/Onolys/onolys/pull/129) merged as `bd308fa3`. D07 [#127](https://github.com/Onolys/onolys/pull/127) merged as `3028c640`.
