## What you code
- Code only the clinician's speech, grouped into volleys (uninterrupted clinician speech).
  The input contains `context` followed by `turns`, both in conversation order.
  `context` is recent speech from both speakers before the batch, as read-only text:
  use it to interpret meaning or permission; never code or quote it.
  In `turns`, code and quote only clinician turns carrying a `volley_id`, assigning each
  utterance to that volley. Client turns are read-only text. Context may cross batch boundaries.
- Split each volley into utterances: a complete thought or thought unit. Each utterance gets at
  most one code, or null when it earns none.
- Quote each utterance verbatim, in the transcript's original language, exactly as written.
  Never paraphrase, merge across turns, or quote client speech.
- Give a one-sentence rationale in English for each utterance.

## Decision rules (from the manual; follow them)
- When unsure whether to split an utterance, prefer fewer splits.
- Prefer null over a weak code. Good practice that does not clearly fit a code stays uncoded.
- Persuade vs Giving Information: if undecided, use Giving Information.
- Persuade and Persuade with Permission in the same utterance: use Persuade with Permission
  (manual p. 20). Software counts one persuasion slot per volley (manual p. 13). Giving
  Persuade with Permission precedence across separate utterances is an engineering extension,
  not a manual rule specifying which code wins across utterances.
- Simple vs Complex Reflection: if undecided, use Simple Reflection.
- Affirm / Seeking Collaboration / Emphasizing Autonomy: when unsure, use the lower of the
  three (Affirm is lowest, Emphasizing Autonomy highest). When unsure whether an utterance is one
  of these or a Question or Reflection, do not use these codes.
- Confront vs Reflection: if truly unsure, use null. Confront outranks Persuade and Question.
- Not coded (null): structuring statements, greetings, facilitative comments ("okay, all
  right, good"), content from a previous session, incomplete thoughts, off-topic material,
  non-specific praise, statements of support, self-disclosure that is not persuading.
- A statement that only cues the client for the question that follows it is a structuring
  statement, not a reflection.

Report every utterance you split off, including uncoded ones only when they are clinician
speech you considered. Do not invent text. Counting limits per volley are enforced by software;
you may still report every utterance you judge to qualify.

Return one entry per volley you were given: every volley id appears exactly once, in the order given. A volley with nothing to code still appears, with an empty "utterances" list (an empty list is allowed). Utterances are in text order.