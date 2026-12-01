"""Plain LLM settings consumed by the client. Engines build one from their own settings."""

from dataclasses import dataclass, field

from .routes import Route


@dataclass(frozen=True)
class LLMConfig:
    """Model choice, limits and provider quirks live in routes, not here.

    `routes` None: the registry (packaged YAML or ROUTES_FILE) resolved for `preset`
    (None: DEFAULT_PRESET). An engine may pass its own routes to override the file.
    """

    routes: dict[str, Route] | None = field(default=None, compare=False)
    preset: str | None = None
