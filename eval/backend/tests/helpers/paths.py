"""Single source for the product config files eval reads (onolys/infra); eval keeps none of its own."""

from pathlib import Path

INFRA = Path(__file__).parents[4] / "onolys" / "infra"
MODELS_YAML = INFRA / "models.yaml"
ROUTES_YAML = INFRA / "staging" / "routes.yaml"
PROD_ROUTES_YAML = INFRA / "prod" / "routes.yaml"
PRICES_YAML = INFRA / "prices.yaml"
