"""Check the flame chart's time axis and label escaping."""

from pathlib import Path
import runpy
from xml.etree import ElementTree


def _renderer():
    return runpy.run_path(str(
        Path(__file__).resolve().parents[2]
        / "examples/observability/trace-flame.py"
    ))


def test_trace_picker_provides_recent_links_and_manual_entry():
    trace_id = "a" * 32
    html = _renderer()["render_picker"]([
        {"traceID": trace_id, "startTimeUnixNano": "1000000000",
         "durationMs": 2150},
        {"traceID": '"><script>alert(1)</script>'},
    ])
    assert f'href="/trace/{trace_id}"' in html
    assert 'name="traceId"' in html
    assert "2.15 s" in html
    assert "<script>" not in html
    assert "No recent RCA traces" in _renderer()["render_picker"]([])


def test_overlapping_spans_keep_their_wall_time_positions():
    renderer = _renderer()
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
