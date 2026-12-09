"""Check which deterministic benchmark scores are safe to publish."""

from rcannon.contracts import RCAReport
from .runner import _citation_scores


def test_citation_scores_count_only_verbatim_evidence():
    report = RCAReport(
        cause="A bad configuration",
        causal_chain="The pod failed",
        supporting_evidence=[" Container FAILED ", "made up log"],
        remediation="Fix config",
        recovery_check="Pod starts",
    )
    scores = _citation_scores(
        report, {"logs": [{"message": "Container failed on startup"}]},
    )
    assert scores == {
        "reasoning_quality": 0.5,
        "unsupported_claims_count": 1,
        "unsupported_claims_rate": 0.5,
    }


def test_free_text_has_no_structured_citation_score():
    assert _citation_scores("A free-text result", {}) == {}
