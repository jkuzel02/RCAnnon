from collections.abc import Callable


def test_baseline_mentions_configmap_and_key(
    complete_prompt: Callable[[str, dict[str, object]], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Baseline response format and incident terms."""
    response = complete_prompt(
        prompt_file="baseline.txt",
        incident_snapshot={"context": incident_context},
    ).strip()

    print("\n===== Baseline Prompt Test Results =====\n")

    # It would be suspicious if the LLM responded with a single JSON
    # without being prompted to do so.
    assert not (response.startswith("{") and response.endswith("}")), response

    print("""✅ Response passed the JSON object brace check
   (the response should NOT be a single valid JSON object).""")

    response_text = response.casefold().replace("config map", "configmap")

    expected_terms = ("configmap", "invoice-settings", "invoice-layout")

    # Check whether all of the present terms are present in the reponse
    for expected_term in expected_terms:
        assert expected_term in response_text, (
            f"Missing expected term in the response: {expected_term}"
        )

        expected_term = f"'{expected_term}'"

    print(f"""✅ Found all expected terms:
     - {"\n     - ".join(expected_terms)}""")

    print("""

===============================================================================
""")
