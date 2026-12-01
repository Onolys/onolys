"""Length limits for LLM-produced free text (code points), shared by every engine.

Overflow handling is per field and follows the engine's existing pattern for bad model output:
tips are dropped with a violation code and re-proposed once; rationales and reasons are truncated
with an info warning (a whole report must not fail over one long sentence); lists are capped.
"""


from .constants import TEXT_CLIP_WORD_BOUNDARY_RATIO


def clip(text: str, limit: int) -> tuple[str, bool]:
    """`text` cut to at most `limit` code points on a word boundary, ending in an ellipsis."""
    if len(text) <= limit:
        return text, False
    cut = text[: limit - 1].rstrip()
    space = cut.rfind(" ")
    if space >= limit * TEXT_CLIP_WORD_BOUNDARY_RATIO:
        cut = cut[:space].rstrip(" ,;:")
    return cut + "…", True
