from collections.abc import Callable


def test_baseline_identifies_missing_configmap_key(
    complete_prompt: Callable[[str, dict[str, object]], str],
    incident_context: dict[str, object],
) -> None:
    """Check that Baseline identifies the missing ConfigMap key.

    Look for invoice-settings, invoice-layout, and wording that
    indicates the key is absent in the model's free-text response.
    """
    # Send the synthetic incident with the Baseline prompt.
    response = complete_prompt(
        prompt_file="baseline.txt",
        context_payload={"context": incident_context}
    )

    print()
    print("=== Test Results ===")

    # Accept both spellings of ConfigMap and check the names of the
    # ConfigMap and its missing key.
    diagnosis = response.casefold().replace("config map", "configmap")

    assert "configmap" in diagnosis
    assert "invoice-settings" in diagnosis
    assert "invoice-layout" in diagnosis

    # Match common ways to say the key is missing.
    missing_phrases = (
        "missing",
        "not found",
        "does not exist",
        "doesn't exist",
        "non-existent",
        "absent",
        "lacks",
        "does not contain",
        "does not define",
        "not present",
    )
    matches = [phrase for phrase in missing_phrases if phrase in diagnosis]
    assert matches, response

    print()
    print("✅ Identified the missing invoice-layout key in invoice-settings.")
    print("   Matched phrases:")
    for match in matches:
        print(f"   - {match}")
