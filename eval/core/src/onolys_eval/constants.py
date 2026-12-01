"""Evaluation identities shared by the CLI, metrics and report parser."""
from typing import Literal

DEFAULT_EVALUATION = "miti"
LINE_TABLE_EVALUATION = DEFAULT_EVALUATION
EVALUATION_IDS = (DEFAULT_EVALUATION, "oneshot-single", "oneshot-split", "miti-parts", "miti-jev")
LINE_EVALUATIONS = (DEFAULT_EVALUATION, "miti-parts", "miti-jev")
EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")

# The one list of endpoints: endpoint -> its evaluation ids. Tests tie it to the engine's
# evaluation folders, the dataset manifests and the report files.
ENDPOINTS = {"miti": EVALUATION_IDS}
Endpoint = Literal["miti"]
