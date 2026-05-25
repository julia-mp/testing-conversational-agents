from models.test_case import DeterministicChecks

def check_must_contain(
    response: str,
    required_terms: list[str],
) -> bool:

    response_lower = response.lower()
    return all(
        term.lower() in response_lower
        for term in required_terms
    )

def check_must_not_contain(
    response: str,
    forbidden_terms: list[str],
) -> bool:
    response_lower = response.lower()
    return all(
        term.lower() not in response_lower
        for term in forbidden_terms
    )

def check_language(
    response: str,
    language: str,
) -> bool:
    if language == "python":
        return (
            "```python" in response.lower()
            or "def " in response
            or "class " in response
        )
    return True

def check_response_not_empty(
    response: str,
) -> bool:
    return bool(
        response
        and response.strip()
    )

def run_deterministic_checks(
    response: str,
    checks: DeterministicChecks,
):
    check_results = {}
    check_results["response_not_empty"] = check_response_not_empty(response)

    if (checks.must_contain):
        check_results["must_contain"] = (
            check_must_contain(response, checks.must_contain)
        )

    if (checks.must_not_contain):
        check_results["must_not_contain"] = (
            check_must_not_contain(response, checks.must_not_contain)
        )

    if (checks.structural.get("language", None)):
        check_results["language"] = (
            check_language(response, checks.structural["language"])
        )
    passed = all(
        check_results.values()
    )

    return {
        "passed": passed,
        "checks": check_results,
    }
