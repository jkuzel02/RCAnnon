"""Render a Tempo trace as a wall-clock flame chart."""

from collections import defaultdict
from datetime import UTC, datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

TRACE_ID = re.compile(r"[0-9A-Fa-f]{32}")
TEMPO = "http://tempo:3200"


def read_tempo(path):
    with urlopen(f"{TEMPO}{path}", timeout=5) as response:
        return json.loads(response.read(4 * 1024**2))


def render_picker(traces, *, unavailable=False):
    rows = []
    for trace in traces:
        trace_id = trace.get("traceID", "")
        if not isinstance(trace_id, str) or not TRACE_ID.fullmatch(trace_id):
            continue
        try:
            started = datetime.fromtimestamp(
                int(trace["startTimeUnixNano"]) / 1e9, tz=UTC,
            )
            duration = float(trace["durationMs"]) / 1000
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            continue
        rows.append((started, trace_id, duration))
    if unavailable:
        recent = "<p>Recent traces are temporarily unavailable.</p>"
    elif rows:
        links = "".join(
            f'<li><a href="/trace/{trace_id}">{started:%Y-%m-%d %H:%M:%S} UTC'
            f' <span>{duration:.2f} s</span></a></li>'
            for started, trace_id, duration in sorted(rows, reverse=True)
        )
        recent = f"<ul>{links}</ul>"
    else:
        recent = "<p>No recent RCA traces. Run an analysis and refresh.</p>"
    return """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Find an RCA trace</title>
<style>
  :root { color-scheme: dark; font: 16px system-ui, sans-serif; }
  body { background: #14191f; color: #edf1f5; margin: 0; }
  main { max-width: 46rem; margin: 3rem auto; padding: 0 1.25rem; }
  form { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem; }
  input, button { font: inherit; padding: .5rem; }
  input { width: min(23rem, 80vw); }
  ul { list-style: none; padding: 0; }
  li { border-top: 1px solid #313943; }
  a { color: #a9d2fa; padding: .65rem 0; display: block; }
  li span { float: right; color: #ccd6e0; }
</style>
<main>
  <h1>Find an RCA trace</h1>
  <form method="get" action="/">
    <label for="trace-id">Trace ID</label>
    <input id="trace-id" name="traceId" required pattern="[0-9a-fA-F]{32}"
           title="32 hexadecimal characters" spellcheck="false">
    <button>Open flame chart</button>
  </form>
  <h2>Recent traces</h2>
  <p>Select a request from the last 24 hours.</p>
""" + recent + "</main></html>"


def render_trace(trace):
    spans = [
        span for batch in trace["batches"] for scope in batch["scopeSpans"]
        for span in scope["spans"]
    ]
    if not spans or len(spans) > 400:
        raise ValueError("Unsupported span count")
    start = min(int(span["startTimeUnixNano"]) for span in spans)
    end = max(int(span["endTimeUnixNano"]) for span in spans)
    total = max(end - start, 1)
    left, width, row_height = 30, 1140, 27
    by_id = {span["spanId"]: span for span in spans}
    children = defaultdict(list)
    for span in spans:
        children[span.get("parentSpanId")].append(span)
    lane_end = []
    boxes = []
    visited = set()

    def place(span, minimum):
        span_id = span["spanId"]
        if span_id in visited:
            return
        visited.add(span_id)
        started = int(span["startTimeUnixNano"])
        finished = max(started, int(span["endTimeUnixNano"]))
        lane = minimum
        while lane < len(lane_end) and lane_end[lane] > started:
            lane += 1
        while lane >= len(lane_end):
            lane_end.append(start)
        lane_end[lane] = finished
        boxes.append((span, lane, started, finished))
        for child in sorted(
            children[span_id], key=lambda item: int(item["startTimeUnixNano"]),
        ):
            place(child, lane + 1)

    for span in sorted(spans, key=lambda item: int(item["startTimeUnixNano"])):
        if span.get("parentSpanId") not in by_id:
            place(span, 0)
    if len(visited) != len(spans):
        raise ValueError("Invalid span hierarchy")

    height = 108 + len(lane_end) * row_height
    markup = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" '
        f'height="{height}" viewBox="0 0 1200 {height}" role="img">',
        '<title>Trace flame chart</title>',
        f'<rect width="1200" height="{height}" rx="7" fill="#14191f"/>',
        '<g font-family="system-ui,sans-serif">',
        '<text x="30" y="34" fill="#edf1f5" font-size="21">'
        f'Trace flame chart · {total / 1e9:.2f} s</text>',
    ]
    for tick in range(6):
        x = left + width * tick / 5
        anchor = "end" if tick == 5 else "start"
        markup.append(
            f'<path d="M{x} 52v{height - 82}" stroke="#313943"/>'
            f'<text x="{x}" y="{height - 14}" text-anchor="{anchor}" '
            f'fill="#bcc5cf" font-size="13">{total * tick / 5e9:.2f} s</text>'
        )
    for span, lane, started, finished in boxes:
        name = span["name"]
        label = name.removeprefix("rcannon.").removeprefix("agent.")
        elapsed_ms = (finished - started) / 1e6
        label = f"{label} · {elapsed_ms / 1000:.2f} s"
        x = left + (started - start) / total * width
        pixels = max(1, (finished - started) / total * width)
        y = 57 + lane * row_height
        color = "#efbc93" if name.startswith("rcannon.agent.") else "#b8c5d4"
        if span.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR"):
            color = "#ec9a99"
        markup.append(
            f'<g class="span"><title>{escape(name)} · {elapsed_ms:.2f} ms'
            f'</title><rect x="{x:.2f}" y="{y}" width="{pixels:.2f}" '
            f'height="23" rx="2" fill="{color}"/>'
        )
        if pixels >= len(label) * 7.5 + 14:
            markup.append(
                f'<text x="{x + 7:.2f}" y="{y + 16}" fill="#19222b" '
                f'font-size="13">{escape(label)}</text>'
            )
        markup.append("</g>")
    return "\n".join([*markup, "</g></svg>"])


class TraceHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path)
        if path.path == "/":
            self.open_picker(path.query)
            return
        match = re.fullmatch(r"/trace/([0-9A-Fa-f]{32})", path.path)
        if not match:
            self.send_error(404, "Use /trace/<trace ID>.")
            return
        try:
            chart = render_trace(read_tempo(f"/api/traces/{match[1].lower()}"))
        except HTTPError as error:
            status = 404 if error.code == 404 else 502
            self.send_error(status, "Trace unavailable.")
            return
        except (URLError, ValueError, KeyError, TypeError):
            self.send_error(502, "Trace unavailable.")
            return
        self.write_document(chart, "image/svg+xml")

    def open_picker(self, query):
        if query:
            try:
                values = parse_qs(query, keep_blank_values=True,
                                  max_num_fields=4)
                trace_id, = values["traceId"]
                trace_id = trace_id.strip().lower()
                if not TRACE_ID.fullmatch(trace_id):
                    raise ValueError("Invalid trace ID")
            except (KeyError, ValueError):
                self.send_error(400, "Enter a 32-character hexadecimal ID.")
                return
            self.send_response(303)
            self.send_header("Location", f"/trace/{trace_id}")
            self.end_headers()
            return
        now = int(time.time())
        params = urlencode({
            "q": '{ resource.service.name = "rcannon" && '
                 'span:name = "rcannon.request" }',
            "start": now - 86400, "end": now, "limit": 20,
        })
        try:
            traces = read_tempo(f"/api/search?{params}")["traces"]
        except (URLError, ValueError, KeyError, TypeError):
            page = render_picker([], unavailable=True)
        else:
            page = render_picker(traces or [])
        self.write_document(page, "text/html")

    def write_document(self, document, media_type):
        encoded = document.encode()
        self.send_response(200)
        self.send_header("Content-Type", f"{media_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; "
            "form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(encoded)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 3001), TraceHandler).serve_forever()
