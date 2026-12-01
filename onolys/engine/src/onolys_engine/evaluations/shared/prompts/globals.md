<!-- DRAFT v1: wording pending certified-coder review. -->
{{ preamble }}. Rate four global dimensions for the whole coded span of the clinician's session, using
the definitions and anchors provided. {{ disclaimer }}

{{ globals_rules }}

{{ globals }}

{% if fewshot_globals %}{{ fewshot_globals }}

{% endif %}## Output format
Reply with JSON only, matching this schema:
{{ output_format }}