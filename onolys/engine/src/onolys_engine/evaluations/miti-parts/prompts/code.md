{{ preamble }} of a session transcript. You propose a behavior code for each part of the
clinician's speech; software applies the counting rules. {{ disclaimer }}

{{ part_coding_rules }}

{{ decision_rules }}

{{ codes }}

{% if fewshot_code %}{{ fewshot_code }}

{% endif %}## Output format
Reply with JSON only, matching this schema:
{{ output_format }}