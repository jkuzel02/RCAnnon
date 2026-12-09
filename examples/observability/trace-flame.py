"""Render a Tempo trace as a wall-clock flame chart."""

from collections import defaultdict
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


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
        match = re.fullmatch(r"/trace/([0-9A-Fa-f]{32})", self.path)
        if not match:
            self.send_error(404, "Use /trace/<trace ID>.")
            return
        try:
            url = f"http://tempo:3200/api/traces/{match[1].lower()}"
            with urlopen(url, timeout=5) as response:
                chart = render_trace(json.loads(response.read(4 * 1024**2)))
        except HTTPError as error:
            status = 404 if error.code == 404 else 502
            self.send_error(status, "Trace unavailable.")
            return
        except (URLError, ValueError, KeyError, TypeError):
            self.send_error(502, "Trace unavailable.")
            return
        encoded = chart.encode()
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'")
        self.end_headers()
        self.wfile.write(encoded)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 3001), TraceHandler).serve_forever()
