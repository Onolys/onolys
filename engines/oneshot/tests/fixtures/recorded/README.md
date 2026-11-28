# Saved response fixtures

These two replies were originally recorded from a provider for synthetic sessions.
After synchronizing the MITI persuasion definitions on 2026-11-24, their response
bytes were reused under the updated request hashes (re-keyed once more when the LLM request shape changed) as **offline structural stubs**.
They are not fresh provider responses to the updated prompt and do not demonstrate
its coding accuracy. No model was called for this synchronization.

Request hash provenance (SHA-256); response content is unchanged:

| Session | Original request | Current structural request | Response bytes SHA-256 |
|---|---|---|---|
| `good_practice` | `78eccc44b0064774023ebe2e5bf374016f16e816a4013df04b34f49a4a440b15` | `41a9b76238ff15e36cc230d4db73d8b73a5e0610191011953d8dfc096cb6b547` | `d8e2df6d789e62711b4b8e3e22fd192c5a343ca0c8e32e078bf22a4fb0eddbbb` |
| `short_session` | `a394e089226936263a52052085d129a382f7517a94e6429fa4750875024d4273` | `ae103d748eea8b193623a23f854322ead70666572e693828c5317e3ab46c5ec1` | `b812a1d91ff10e5fb8382135f1fe8c32b94eb6bd8ce8fe25d83e73239422b064` |
