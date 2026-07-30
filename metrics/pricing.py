import sys
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_PRICING_PATH = ROOT / "experiments" / "pricing.yaml"

_PER_MTOK = 1_000_000


class ModelPrice(BaseModel):
    """USD per million tokens. None means "not filled in yet", never free."""

    input_per_mtok: float | None = None
    output_per_mtok: float | None = None

    @property
    def is_complete(self) -> bool:
        return self.input_per_mtok is not None and self.output_per_mtok is not None


class Pricing(BaseModel):
    """A dated price table, plus the lookups the metrics phase needs."""
    updated: str | date | None = None
    source: str | dict[str, str] | None = None
    models: dict[str, ModelPrice] = Field(default_factory=dict)

    def can_price(self, model: str | None) -> bool:
        price = self.models.get(model or "")
        return price is not None and price.is_complete

    def cost_usd(
        self,
        model: str | None,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> float | None:
        """USD for one run, or None when anything it needs is unknown."""
        if not self.can_price(model) or input_tokens is None or output_tokens is None:
            return None
        price = self.models[model]
        return (
            input_tokens * price.input_per_mtok + output_tokens * price.output_per_mtok
        ) / _PER_MTOK

    def unpriced(self, models) -> list[str]:
        """The given model ids this table cannot price, for reporting."""
        return sorted({m for m in models if not self.can_price(m)})


def load_pricing(pricing_path: Path | str | None = None) -> Pricing:
    path = Path(pricing_path) if pricing_path else DEFAULT_PRICING_PATH
    if not path.exists():
        return Pricing()
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return Pricing(
        updated=data.get("updated"),
        source=data.get("source"),
        models={
            model: ModelPrice(**(entry or {}))
            for model, entry in (data.get("models") or {}).items()
        },
    )
