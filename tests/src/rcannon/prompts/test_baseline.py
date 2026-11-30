from collections.abc import Callable


def test_baseline_identifies_missing_configmap(
    complete_prompt: Callable[[str, dict[str, object]], str],
    incident_context: dict[str, object],
) -> None:
    """Check that the Baseline prompt identifies the missing ConfigMap.

    Look for the checkout-settings name and a phrase that indicates
    the ConfigMap is missing in the model's free-text response.
    """
    # Send the synthetic incident with the Baseline prompt.
    response = complete_prompt(
        prompt_file="baseline.txt",
        context_payload={"context": incident_context}
    )

    print()
    print("=== Test Results ===")

    # Accept both spellings of ConfigMap and check the resource name.
    diagnosis = response.casefold().replace("config map", "configmap")

    assert "configmap" in diagnosis
    assert "checkout-settings" in diagnosis

    # Match common ways to say the ConfigMap does not exist.
    missing_phrases = (
        "missing",
        "not found",
        "does not exist",
        "doesn't exist",
        "non-existent"
    )
    matches = [phrase for phrase in missing_phrases if phrase in diagnosis]
    assert matches, response

    print()
    print("✅ Identified the missing checkout-settings ConfigMap.")
    print("   Matched phrases:")
    for match in matches:
        print(f"   - {match}")
