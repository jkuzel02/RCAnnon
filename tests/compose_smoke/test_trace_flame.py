"""Check the flame chart's time axis and label escaping."""

from pathlib import Path
import runpy
from xml.etree import ElementTree


def test_overlapping_spans_keep_their_wall_time_positions():
    renderer = runpy.run_path(str(
        Path(__file__).resolve().parents[2]
        / "examples/observability/trace-flame.py"
    ))
    trace = {"batches": [{"scopeSpans": [{"spans": [
        {"spanId": "root", "name": "request", "startTimeUnixNano": "0",
         "endTimeUnixNano": "1000"},
        {"spanId": "a", "parentSpanId": "root", "name": "<script>",
         "startTimeUnixNano": "250", "endTimeUnixNano": "750"},
        {"spanId": "b", "parentSpanId": "root", "name": "parallel",
         "startTimeUnixNano": "250", "endTimeUnixNano": "500"},
    ]}]}]}
    svg = ElementTree.fromstring(renderer["render_trace"](trace))
    namespace = {"svg": "http://www.w3.org/2000/svg"}
    spans = svg.findall(".//svg:g[@class='span']/svg:rect", namespace)
    assert len(spans) == 3
    assert spans[1].get("x") == spans[2].get("x")
    assert spans[1].get("y") != spans[2].get("y")
    assert svg.find(".//svg:script", namespace) is None
