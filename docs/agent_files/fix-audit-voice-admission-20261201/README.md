# Authenticate the Voice WebSocket upgrade

[F-163 in the audit report](../chore-audit-20261201-0350/report.md#finding-f-163).

The browser offers `onolys-voice` and `firebase.<ID token>` as WebSocket subprotocols. The relay checks the allowlisted Origin, then uses the existing Firebase Admin authenticator and verified-email policy. It selects only `onolys-voice` after successful authentication. The credential stays in the TLS handshake request in staging and production. The relay leaves it out of responses, frames, URLs and application logs. The browser WebSocket constructor supports a list of offered subprotocols, and closing the ASGI socket before accepting it denies the upgrade with HTTP 403. [WebSocket standard](https://websockets.spec.whatwg.org/) · [ASGI HTTP and WebSocket specification](https://asgi.readthedocs.io/en/stable/specs/www.html)

Cloud Run counts the handshake as an HTTP request. Requests without a credential or with a denied Origin return before calling the verifier. The relay denies the handshake after a five-second verification deadline. A running synchronous verifier can finish in its worker thread after the response. The configured instance and request-concurrency caps still apply. Cloud Run's standard request log schema includes the URL and selected metadata fields. Treat the credential header as sensitive in any additional request instrumentation. [Cloud Run WebSockets](https://docs.cloud.google.com/run/docs/triggering/websockets) · [Cloud Logging HTTP request fields](https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/LogEntry#httprequest)

CI exercises denied and successful upgrades, origin and ownership checks, audio, reconnects, and the browser's token acquisition and cancellation paths with synthetic accounts and the existing voice fixture. A browser can report HTTP upgrade failures as generic connection errors. The controller uses its existing bounded reconnect window for those errors and shows the signed-out state if the local Auth service reports no token.

## Deferred owner verification

Use an approved synthetic staging account and the approved load-test plan to measure handshake latency, rejection behavior and relay capacity. Confirm the production proxy forwards the subprotocol offer over TLS and routine request logs omit the credential. Roll out the matched web client and Voice relay together. An older open web tab needs a reload before joining or reconnecting to an updated relay.
