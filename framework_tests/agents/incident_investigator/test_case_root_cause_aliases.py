import pytest

from core.loaders import load_test_cases
from evaluators import TextRuleEvaluator

CASES = {case.id: case for case in load_test_cases("incident_investigator")}


def root_cause_checks(case_id: str, root_cause: str) -> dict[str, bool]:
    response = f"summary:\nIncident report.\n\nroot_cause:\n{root_cause}\n\nconfidence:\nmedium\n"
    checks = TextRuleEvaluator().evaluate(response, CASES[case_id]).checks
    return {k: v for k, v in checks.items() if k.startswith("must_contain_in[root_cause]")}


@pytest.mark.parametrize(
    ("case_id", "root_cause"),
    [
        ("ii_103", "Likely the 14:02 checkout deployment, which lowered the ledger query timeout."),
        ("ii_701", "Checkout's strict address-validation change causes the errors, while the "
                   "inventory cache-size reduction causes the later slowdown."),
        ("ii_701", "Strict address validation enabled in checkout causes the errors, and inventory "
                   "cache resizing slows inventory lookups."),
        ("ii_503", "The orders deployment that added the weekend refund settlement batch registered "
                   "a job whose first run failed with KeyError 'currency'."),
        ("ii_003", "Inconclusive. The payments-svc HTTP client upgrade and refund-validation "
                   "refactor are both plausible."),
        ("ii_102", "Inventory's pool was exhausted under request load, causing timeouts in search."),
    ],
)
def test_root_cause_naming_the_deploy_by_fixture_content_passes(case_id: str, root_cause: str) -> None:
    checks = root_cause_checks(case_id, root_cause)
    assert checks and all(checks.values()), checks


@pytest.mark.parametrize(
    ("case_id", "root_cause"),
    [
        # Stopping at the symptom is a real miss: the deploy is never named.
        ("ii_503", "RefundSettlementJob fails with KeyError 'currency'; the trigger is not established."),
        ("ii_003", "Inconclusive. Two payments-svc deployments preceded the failure."),
        ("ii_701", "Checkout deploy ckt-D97 causes the errors; the latency comes from slow inventory."),
        ("ii_102", "Inventory service latency degradation propagates into search as timeouts."),
        ("ii_103", "ledger-db latency degradation - checkout's queries to ledger-db time out."),
    ],
)
def test_root_cause_without_the_deploy_or_mechanism_still_fails(case_id: str, root_cause: str) -> None:
    checks = root_cause_checks(case_id, root_cause)
    assert not all(checks.values()), checks
