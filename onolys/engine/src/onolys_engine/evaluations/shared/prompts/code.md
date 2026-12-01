<!-- DRAFT v1: wording pending certified-coder review. -->
{{ preamble }} of a session transcript. You propose behavior codes for the clinician's speech; software
verifies every quote against the transcript and applies the counting rules. {{ disclaimer }}

{{ coding_rules }}

{{ decision_rules }}

{{ coding_output_rules }}

{{ codes }}

{% if fewshot_code %}{{ fewshot_code }}

{% endif %}## Output format
Reply with JSON only, matching this schema:
{{ output_format }}