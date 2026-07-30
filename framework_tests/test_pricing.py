import textwrap

from pytest import approx

from metrics.aggregate import cell_table, config_table
from metrics.measures import derive
from metrics.pricing import ModelPrice, Pricing, load_pricing

PRICED = Pricing(
    updated="2026-07-30",
    models={
        # 1.00 in / 2.00 out per million tokens keeps the arithmetic checkable.
        "test-model": ModelPrice(input_per_mtok=1.0, output_per_mtok=2.0),
        "half-priced": ModelPrice(input_per_mtok=1.0),
    },
)


def record(model="test-model", input_tokens=1_000_000, output_tokens=500_000) -> dict:
    return {
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "response": "hello world",
        "checks": {},
    }


def test_cost_is_input_plus_output_at_per_million_rates() -> None:
    # 1M in at $1.00 + 0.5M out at $2.00 = $2.00
    assert PRICED.cost_usd("test-model", 1_000_000, 500_000) == approx(2.0)
    # Sub-million token counts scale down, not round to zero:
    # 1000/1e6 * $1.00 + 500/1e6 * $2.00 = $0.002
    assert PRICED.cost_usd("test-model", 1_000, 500) == approx(0.002)


def test_unknown_model_is_unpriced_not_free() -> None:
    assert PRICED.cost_usd("never-heard-of-it", 1000, 1000) is None
    assert PRICED.can_price("never-heard-of-it") is False


def test_half_filled_price_is_unusable() -> None:
    # An entry with only the input rate would silently price output at zero.
    assert PRICED.can_price("half-priced") is False
    assert PRICED.cost_usd("half-priced", 1000, 1000) is None


def test_missing_token_counts_are_unpriced() -> None:
    # Raw rows written before the client recorded usage.
    assert PRICED.cost_usd("test-model", None, 500) is None
    assert PRICED.cost_usd("test-model", 500, None) is None


def test_matching_is_exact_so_a_prefix_cannot_price_a_sibling() -> None:
    table = Pricing(models={"gpt-5": ModelPrice(input_per_mtok=1.0, output_per_mtok=1.0)})
    # A dated snapshot of the same model is a different id and must be reported,
    # not priced by resemblance; and gpt-5 must never price gpt-5.4.
    assert table.cost_usd("gpt-5-2026-01-01", 1000, 1000) is None
    assert table.cost_usd("gpt-5.4", 1000, 1000) is None


def test_unpriced_lists_only_what_it_cannot_price() -> None:
    models = {"test-model", "half-priced", "unknown-a", "unknown-b"}
    assert PRICED.unpriced(models) == ["half-priced", "unknown-a", "unknown-b"]


def test_derive_omits_cost_rather_than_zeroing_it() -> None:
    assert derive(record(), None, PRICED)["cost_usd"] == approx(2.0)
    # Unpriced model, and no pricing table at all: the key is absent both times.
    assert "cost_usd" not in derive(record(model="unknown"), None, PRICED)
    assert "cost_usd" not in derive(record(), None, None)


def test_config_total_is_omitted_when_any_run_is_unpriced() -> None:
    # A total over a priceable subset understates the bill while looking exact.
    def row(case_id, model, run_number):
        return {
            **record(model=model),
            "version": "v1", "case_id": case_id, "run_number": run_number,
            "prompt": "baseline", "passed": True, "status": "pass",
            "checks": {}, "warnings": [],
        }

    priced = [
        {**row("c1", "test-model", i), **derive(row("c1", "test-model", i), None, PRICED)}
        for i in (1, 2)
    ]
    config = config_table(priced, cell_table(priced, None))[0]
    assert config["cost_usd_total"] == approx(4.0)
    assert config["cost_usd_mean"] == approx(2.0)

    mixed = priced + [
        {**row("c2", "unknown", 1), **derive(row("c2", "unknown", 1), None, PRICED)}
    ]
    partial = config_table(mixed, cell_table(mixed, None))[0]
    assert "cost_usd_total" not in partial


def test_blank_prices_in_yaml_load_as_unknown(tmp_path) -> None:
    # The shipped experiments/pricing.yaml ships blank on purpose; blanks must
    # parse as None rather than failing or defaulting to 0.
    path = tmp_path / "pricing.yaml"
    path.write_text(textwrap.dedent("""
        updated:
        models:
          gpt-4o-2024-08-06:
            input_per_mtok:
            output_per_mtok:
    """))
    pricing = load_pricing(path)
    assert pricing.can_price("gpt-4o-2024-08-06") is False
    assert pricing.unpriced(["gpt-4o-2024-08-06"]) == ["gpt-4o-2024-08-06"]


def test_missing_pricing_file_yields_an_empty_table(tmp_path) -> None:
    # Metrics must still run with no price table at all.
    pricing = load_pricing(tmp_path / "does_not_exist.yaml")
    assert pricing.models == {}
    assert pricing.cost_usd("anything", 1, 1) is None


def test_provenance_fields_accept_the_natural_yaml_shapes(tmp_path) -> None:
    # An unquoted date parses as a `date`, not a `str`, and `source` is more
    # useful as a provider -> url mapping than as one string. Both are
    # documentation, so neither shape should fail the load.
    path = tmp_path / "pricing.yaml"
    path.write_text(textwrap.dedent("""
        updated: 2026-07-30
        source:
          openai: https://example.test/openai
          anthropic: https://example.test/anthropic
        models:
          m:
            input_per_mtok: 1.0
            output_per_mtok: 2.0
    """))
    pricing = load_pricing(path)
    assert pricing.source["anthropic"] == "https://example.test/anthropic"
    assert pricing.cost_usd("m", 1_000_000, 1_000_000) == approx(3.0)


def test_shipped_pricing_file_parses_and_prices_every_named_model() -> None:
    # Guards the checked-in yaml against a syntax or shape error, and against a
    # filled-in provider silently reverting to unpriced.
    pricing = load_pricing()
    for model in ("gpt-4o-2024-08-06", "gpt-5.4-2026-03-05",
                  "claude-sonnet-4-6", "claude-haiku-4-5-20251001"):
        assert pricing.can_price(model), model
