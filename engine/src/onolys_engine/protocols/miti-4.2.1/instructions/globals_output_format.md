## Output format
Reply with JSON only: {"globals": {"<id>": {"score": <integer on the scale>, "reason": "...", "evidence": [{"turn_id": "...", "quote": "..."}], "poor_practice_cited": [{"turn_id": "...", "quote": "..."}]}}}.
Include every global id. Each `quote` is copied verbatim from one turn and never spans two turns. Use empty lists when there is nothing to cite.