## Coding transcript parts

These directions supersede the earlier directions to split speech into utterances,
identify volleys, quote transcript text, and give rationales. Use the same behavior
code definitions and treat each supplied part as one unit.

An `id` marks a clinician part to code in this batch. Parts with only `text`,
plain-text turns, and the preceding context are read-only. Use them to interpret
the active parts and never assign them a code.

Return a JSON object with a `parts` array containing exactly one entry per supplied
part ID, in input order. Each entry has only `id` and `code`. Copy the ID exactly
and use the applicable behavior code ID or `code: null` when none applies. Omit
quotes, reasons, and all other fields.
