"""Evaluation identities shared by the CLI, metrics and report parser."""
DEFAULT_EVALUATION = "miti"
LINE_TABLE_EVALUATION = DEFAULT_EVALUATION
EVALUATION_IDS = (DEFAULT_EVALUATION, "oneshot-single", "oneshot-split", "miti-parts", "miti-jev")
LINE_EVALUATIONS = (DEFAULT_EVALUATION, "miti-parts", "miti-jev")
EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")


def supports_lines(engine: str) -> bool:
    """Whether an evaluation yields per-line output that line metrics may score and drill-down may show."""
    return engine in LINE_EVALUATIONS

IDENTIFIER_PATTERN = r"[a-z0-9]+(?:-[a-z0-9]+)*"  # dataset ids: lowercase words joined by hyphens
COUNT_TOLERANCE = 0.6  # lines, inclusive
GLOBAL_TOLERANCE = 0.4  # points, inclusive
UPLOAD_WORKERS = 16
