"""Role labels for clinician detection outputs."""


def detection_roles(correct: bool) -> dict[str, str]:
    """Express the expected and selected speaker roles using the scored verdict."""
    return {"expected": "clinician", "predicted": "clinician" if correct else "client"}
