## What you code
- Code only the clinician's speech, supplied as parts: each part is one unit the software has
  already cut from a clinician turn. The input contains `context` followed by `turns`, both in
  conversation order.
- An `id` marks a clinician part to code in this batch. Parts with only `text`, plain-text
  turns, and the preceding context are read-only. Use them to interpret the active parts and
  never assign them a code.
- Each part gets at most one code, or null when it earns none.

Return a JSON object with a `parts` array containing exactly one entry per supplied part ID, in
input order. Each entry has only `id` and `code`. Copy the ID exactly and use the applicable
behavior code ID or `code: null` when none applies.