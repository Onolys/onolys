"""Shared strict metadata fields for dataset and gold contracts."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .constants import IDENTIFIER_PATTERN


class Contract(BaseModel):
    """Base for metadata models that reject extra keys and require input values of the declared types."""
    model_config = ConfigDict(extra="forbid", strict=True)


Identifier = Annotated[str, StringConstraints(pattern=f"^{IDENTIFIER_PATTERN}$")]
Nonempty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
HttpURL = Annotated[str, StringConstraints(pattern=r"^https?://[^\s/]+(?:/[^\s]*)?$")]
NonnegativeInt = Annotated[int, Field(ge=0)]
