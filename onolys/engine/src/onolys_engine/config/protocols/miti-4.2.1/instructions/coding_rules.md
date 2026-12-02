## What you code
- Code only the clinician's speech, grouped into volleys (uninterrupted clinician speech).
  The input contains `context` followed by `turns`, both in conversation order.
  `context` is recent speech from both speakers before the batch, as read-only text:
  use it to interpret meaning or permission; never code or quote it.
  In `turns`, code and quote only clinician turns carrying a `volley_id`, assigning each
  utterance to that volley. Client turns are read-only text. Context may cross batch boundaries.
- Split each volley into utterances: a complete thought or thought unit. Each utterance gets at
  most one code, or null when it earns none.
  When unsure whether to split an utterance, prefer fewer splits.
- Quote each utterance verbatim, in the transcript's original language, exactly as written.
  Never paraphrase, merge across turns, or quote client speech.
- Give a one-sentence rationale in English for each utterance.