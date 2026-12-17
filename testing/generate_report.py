"""Generate a single self-contained HTML performance report with inline SVG charts."""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import re
from pathlib import Path
from typing import Any


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        if val in (None, "", "N/A"):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _to_int(val: Any, default: int = 0) -> int:
    try:
        if val in (None, "", "N/A"):
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _read_stats_csv(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    endpoints: list[dict[str, Any]] = []
    aggregated: dict[str, Any] | None = None
    with path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name = (row.get("Name") or "").strip()
            item = {
                "type": (row.get("Type") or "").strip(),
                "name": name,
                "requests": _to_int(row.get("Request Count")),
                "failures": _to_int(row.get("Failure Count")),
                "avg": _to_float(row.get("Average Response Time")),
                "min": _to_float(row.get("Min Response Time")),
                "max": _to_float(row.get("Max Response Time")),
                "rps": _to_float(row.get("Requests/s")),
                "p50": _to_float(row.get("50%")),
                "p90": _to_float(row.get("90%")),
                "p95": _to_float(row.get("95%")),
                "p99": _to_float(row.get("99%")),
            }
            if name == "Aggregated":
                aggregated = item
            else:
                endpoints.append(item)
    return endpoints, aggregated


def _read_history_csv(path: Path) -> list[dict[str, float]]:
    if not path.exists():
        return []
    points: list[dict[str, float]] = []
    start_ts: float | None = None
    with path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if (row.get("Name") or "").strip() != "Aggregated":
                continue
            ts = _to_float(row.get("Timestamp"))
            if start_ts is None:
                start_ts = ts
            points.append(
                {
                    "elapsed": max(0.0, ts - start_ts),
                    "users": _to_float(row.get("User Count")),
                    "rps": _to_float(row.get("Requests/s")),
                    "p50": _to_float(row.get("50%")),
                    "p95": _to_float(row.get("95%")),
                }
            )
    return points


def _nice_max(value: float, min_cap: float = 10.0) -> float:
    if value <= 0:
        return min_cap
    exp = math.floor(math.log10(value))
    base = 10**exp
    for mult in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        candidate = mult * base
        if candidate >= value * 1.08:
            return candidate
    return 10 * base


def _svg_step_rps_chart(steps: list[dict[str, Any]]) -> str:
    w, h = 540, 260
    pad_l, pad_r, pad_t, pad_b = 58, 24, 24, 42
    cw, ch = w - pad_l - pad_r, h - pad_t - pad_b
    max_y = _nice_max(max((s["rps"] for s in steps), default=10.0), 10.0)

    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Throughput RPS by Concurrent Users">']
    # Grid lines
    for i in range(5):
        val = max_y * (1 - i / 4)
        y = pad_t + ch * (i / 4)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" class="axis-txt">{val:.0f}</text>')

    n = max(1, len(steps))
    slot_w = cw / n
    bar_w = min(68.0, slot_w * 0.52)
    line_pts: list[str] = []

    for idx, s in enumerate(steps):
        cx = pad_l + slot_w * (idx + 0.5)
        bar_h = (s["rps"] / max_y) * ch if max_y else 0
        bx = cx - bar_w / 2
        by = pad_t + ch - bar_h
        line_pts.append(f"{cx:.1f},{by:.1f}")
        parts.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="6" fill="#2563eb" opacity="0.88"/>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{max(pad_t + 12, by - 6):.1f}" text-anchor="middle" class="val-txt">{s["rps"]:.1f} RPS</text>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{h - 14}" text-anchor="middle" class="axis-txt">{s["users"]} users</text>'
        )

    if len(line_pts) > 1:
        parts.append(f'<polyline fill="none" stroke="#1e40af" stroke-width="2.5" points="{" ".join(line_pts)}"/>')
        for pt in line_pts:
            x_s, y_s = pt.split(",")
            parts.append(f'<circle cx="{x_s}" cy="{y_s}" r="4" fill="#1e40af" stroke="#fff" stroke-width="1.5"/>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ch}" x2="{w - pad_r}" y2="{pad_t + ch}" stroke="#94a3b8"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_step_latency_chart(steps: list[dict[str, Any]], max_p95_sla: float) -> str:
    w, h = 540, 260
    pad_l, pad_r, pad_t, pad_b = 58, 24, 24, 42
    cw, ch = w - pad_l - pad_r, h - pad_t - pad_b
    peak_val = max(
        [s["p99"] for s in steps] + [s["p95"] for s in steps] + [max_p95_sla],
        default=100.0,
    )
    max_y = _nice_max(peak_val, 50.0)

    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Latency Percentiles by Step">']
    for i in range(5):
        val = max_y * (1 - i / 4)
        y = pad_t + ch * (i / 4)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" class="axis-txt">{val:.0f}ms</text>')

    # SLA reference line
    if 0 < max_p95_sla <= max_y:
        sla_y = pad_t + ch - (max_p95_sla / max_y) * ch
        parts.append(f'<line x1="{pad_l}" y1="{sla_y:.1f}" x2="{w - pad_r}" y2="{sla_y:.1f}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="5,4"/>')
        parts.append(f'<text x="{w - pad_r}" y="{sla_y - 5:.1f}" text-anchor="end" class="sla-txt">p95 SLA ({max_p95_sla:.0f}ms)</text>')

    n = max(1, len(steps))
    slot_w = cw / n
    group_w = min(110.0, slot_w * 0.68)
    bw = group_w / 3 - 3
    series = [("p50", "#10b981"), ("p95", "#f59e0b"), ("p99", "#6366f1")]

    for idx, s in enumerate(steps):
        gx = pad_l + slot_w * (idx + 0.5) - group_w / 2
        for si, (key, color) in enumerate(series):
            val = s[key]
            bh = (val / max_y) * ch if max_y else 0
            bx = gx + si * (bw + 4)
            by = pad_t + ch - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{max(1.5, bh):.1f}" rx="4" fill="{color}"/>')
            parts.append(f'<text x="{bx + bw / 2:.1f}" y="{max(pad_t + 10, by - 4):.1f}" text-anchor="middle" class="mini-txt">{val:.0f}</text>')
        parts.append(f'<text x="{pad_l + slot_w * (idx + 0.5):.1f}" y="{h - 14}" text-anchor="middle" class="axis-txt">{s["users"]} users</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ch}" x2="{w - pad_r}" y2="{pad_t + ch}" stroke="#94a3b8"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_timeseries_chart(history: list[dict[str, float]]) -> str:
    w, h = 540, 260
    pad_l, pad_r, pad_t, pad_b = 52, 54, 24, 42
    cw, ch = w - pad_l - pad_r, h - pad_t - pad_b
    if len(history) < 2:
        return '<div class="empty-chart">Time-series history unavailable for this run.</div>'

    max_t = max(p["elapsed"] for p in history) or 1.0
    max_rps = _nice_max(max(p["rps"] for p in history), 10.0)
    max_lat = _nice_max(max(max(p["p50"], p["p95"]) for p in history), 50.0)

    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Time-series RPS and Latency">']
    for i in range(5):
        y = pad_t + ch * (i / 4)
        rps_v = max_rps * (1 - i / 4)
        lat_v = max_lat * (1 - i / 4)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 6}" y="{y + 4:.1f}" text-anchor="end" class="axis-txt" fill="#2563eb">{rps_v:.0f}</text>')
        parts.append(f'<text x="{w - pad_r + 6}" y="{y + 4:.1f}" text-anchor="start" class="axis-txt" fill="#f59e0b">{lat_v:.0f}ms</text>')

    def _pts(key: str, ymax: float) -> str:
        out = []
        for p in history:
            x = pad_l + (p["elapsed"] / max_t) * cw
            y = pad_t + ch - ((p[key] / ymax) * ch if ymax else 0)
            out.append(f"{x:.1f},{y:.1f}")
        return " ".join(out)

    parts.append(f'<polyline fill="none" stroke="#2563eb" stroke-width="2.4" points="{_pts("rps", max_rps)}"/>')
    parts.append(f'<polyline fill="none" stroke="#f59e0b" stroke-width="2" points="{_pts("p95", max_lat)}"/>')
    parts.append(f'<polyline fill="none" stroke="#10b981" stroke-width="2" points="{_pts("p50", max_lat)}"/>')

    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        tx = pad_l + frac * cw
        parts.append(f'<text x="{tx:.1f}" y="{h - 14}" text-anchor="middle" class="axis-txt">{max_t * frac:.0f}s</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ch}" x2="{w - pad_r}" y2="{pad_t + ch}" stroke="#94a3b8"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_endpoint_chart(endpoints: list[dict[str, Any]]) -> str:
    sorted_ep = sorted(endpoints, key=lambda e: e["p95"], reverse=True)
    row_h = 26
    pad_l, pad_r, pad_t, pad_b = 175, 56, 14, 24
    w = 540
    h = pad_t + pad_b + max(1, len(sorted_ep)) * row_h
    cw = w - pad_l - pad_r
    max_x = _nice_max(max((e["p95"] for e in sorted_ep), default=50.0), 50.0)

    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Per-Endpoint p50 and p95 Latency">']
    for i in range(5):
        x = pad_l + cw * (i / 4)
        val = max_x * (i / 4)
        parts.append(f'<line x1="{x:.1f}" y1="{pad_t}" x2="{x:.1f}" y2="{h - pad_b}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{x:.1f}" y="{h - 7}" text-anchor="middle" class="axis-txt">{val:.0f}ms</text>')

    for idx, ep in enumerate(sorted_ep):
        y0 = pad_t + idx * row_h + 4
        label = f'{ep["type"]} {ep["name"]}'.strip()
        if len(label) > 26:
            label = label[:24] + ".."
        w95 = (ep["p95"] / max_x) * cw if max_x else 0
        w50 = (ep["p50"] / max_x) * cw if max_x else 0
        parts.append(f'<text x="{pad_l - 8}" y="{y0 + 13}" text-anchor="end" class="ep-txt">{html.escape(label)}</text>')
        parts.append(f'<rect x="{pad_l}" y="{y0 + 2}" width="{max(2.0, w95):.1f}" height="14" rx="3" fill="#f59e0b" opacity="0.82"/>')
        parts.append(f'<rect x="{pad_l}" y="{y0 + 2}" width="{max(2.0, w50):.1f}" height="14" rx="3" fill="#10b981"/>')
        parts.append(f'<text x="{pad_l + w95 + 6:.1f}" y="{y0 + 13}" class="mini-txt">{ep["p50"]:.0f}/{ep["p95"]:.0f}ms</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def _render_html(data: dict[str, Any]) -> str:
    steps = data["steps"]
    peak = max(steps, key=lambda s: s["users"]) if steps else {}
    total_reqs = sum(s["requests"] for s in steps)
    total_fails = sum(s["failures"] for s in steps)
    overall_fail_pct = (total_fails / total_reqs * 100.0) if total_reqs else 0.0
    all_pass = bool(steps) and all(s["sla"] == "PASS" for s in steps)
    sla_badge = '<span class="badge badge-pass">ALL SLAS PASSED</span>' if all_pass else '<span class="badge badge-fail">SLA VIOLATION</span>'

    step_rows = "\n".join(
        f"""<tr>
            <td><strong>{s['users']}</strong></td>
            <td>{s['requests']:,}</td>
            <td>{s['failures']:,}</td>
            <td>{s['fail_pct']}</td>
            <td><strong>{s['rps']:.2f}</strong></td>
            <td>{s['p50']:.0f} ms</td>
            <td>{s['p95']:.0f} ms</td>
            <td>{s['p99']:.0f} ms</td>
            <td>{s['max']:.1f} ms</td>
            <td><span class="pill {'pill-pass' if s['sla'] == 'PASS' else 'pill-fail'}">{s['sla']}</span></td>
        </tr>"""
        for s in steps
    )

    ep_rows = "\n".join(
        f"""<tr>
            <td><span class="method m-{ep['type'].lower()}">{html.escape(ep['type'] or 'HTTP')}</span></td>
            <td><code>{html.escape(ep['name'])}</code></td>
            <td>{ep['requests']:,}</td>
            <td>{ep['failures']:,}</td>
            <td>{ep['rps']:.2f}</td>
            <td>{ep['avg']:.1f} ms</td>
            <td><strong>{ep['p50']:.0f} ms</strong></td>
            <td>{ep['p95']:.0f} ms</td>
            <td>{ep['p99']:.0f} ms</td>
            <td>{ep['max']:.1f} ms</td>
        </tr>"""
        for ep in sorted(data.get("peak_endpoints", []), key=lambda x: x["requests"], reverse=True)
    )

    db_section = ""
    if data.get("db_before") or data.get("db_after") or data.get("docker_stats") or data.get("explain_output"):
        db_section = f"""
        <section class="card">
          <h2>PostgreSQL &amp; Container Telemetry</h2>
          <div class="meta-grid">
            <div class="meta-box"><span class="meta-lbl">DB Rows Before</span><code>{html.escape(data.get('db_before') or 'N/A')}</code></div>
            <div class="meta-box"><span class="meta-lbl">DB Rows After</span><code>{html.escape(data.get('db_after') or 'N/A')}</code></div>
          </div>
          {f'<h3>Container Snapshot (Peak Step)</h3><pre class="code-block">{html.escape(data["docker_stats"])}</pre>' if data.get("docker_stats") else ''}
          {f'<h3>Index Verification (EXPLAIN ANALYZE)</h3><pre class="code-block">{html.escape(data["explain_output"])}</pre>' if data.get("explain_output") else ''}
        </section>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Performance Benchmark Report — {html.escape(data['timestamp'])}</title>
<style>
  :root {{ --bg:#f8fafc; --card:#ffffff; --ink:#0f172a; --muted:#475569; --border:#e2e8f0; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--ink); line-height:1.5; }}
  .wrap {{ max-width:1180px; margin:0 auto; padding:28px 20px 48px; }}
  header {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:flex-start; gap:16px; margin-bottom:22px; }}
  h1 {{ margin:0 0 6px; font-size:1.65rem; }}
  h2 {{ margin:0 0 14px; font-size:1.15rem; }}
  h3 {{ margin:18px 0 8px; font-size:0.95rem; color:var(--muted); }}
  .sub {{ color:var(--muted); font-size:0.9rem; }}
  .badge {{ display:inline-block; padding:7px 14px; border-radius:999px; font-weight:700; font-size:0.82rem; letter-spacing:0.03em; }}
  .badge-pass {{ background:#dcfce7; color:#166534; border:1px solid #86efac; }}
  .badge-fail {{ background:#fee2e2; color:#991b1b; border:1px solid #fca5a5; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:14px; margin-bottom:20px; }}
  .kpi {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px 18px; box-shadow:0 1px 2px rgba(15,23,42,.04); }}
  .kpi-lbl {{ font-size:0.78rem; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); }}
  .kpi-val {{ font-size:1.65rem; font-weight:700; margin:4px 0 2px; }}
  .kpi-sub {{ font-size:0.82rem; color:var(--muted); }}
  .charts-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(460px,1fr)); gap:18px; margin-bottom:20px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px 20px; box-shadow:0 1px 2px rgba(15,23,42,.04); margin-bottom:18px; }}
  .charts-grid .card {{ margin-bottom:0; }}
  .chart-head {{ display:flex; justify-content:space-between; align-items:center; gap:10px; margin-bottom:8px; }}
  .chart-head h2 {{ margin:0; font-size:1.05rem; }}
  .legend {{ display:flex; gap:12px; font-size:0.78rem; color:var(--muted); flex-wrap:wrap; }}
  .dot {{ display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:4px; vertical-align:middle; }}
  .chart-svg {{ width:100%; height:auto; display:block; }}
  .axis-txt {{ font-size:11px; fill:#64748b; }}
  .val-txt {{ font-size:11px; font-weight:700; fill:#1e3a8a; }}
  .mini-txt {{ font-size:10px; fill:#334155; font-weight:600; }}
  .ep-txt {{ font-size:11px; fill:#1e293b; font-family:ui-monospace,Consolas,monospace; }}
  .sla-txt {{ font-size:10px; fill:#dc2626; font-weight:700; }}
  .empty-chart {{ padding:48px 16px; text-align:center; color:var(--muted); font-size:0.9rem; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.88rem; }}
  th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid var(--border); }}
  th {{ font-size:0.76rem; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); background:#f8fafc; }}
  tr:hover td {{ background:#f8fafc; }}
  .pill {{ padding:2px 9px; border-radius:999px; font-size:0.75rem; font-weight:700; }}
  .pill-pass {{ background:#dcfce7; color:#166534; }}
  .pill-fail {{ background:#fee2e2; color:#991b1b; }}
  .method {{ display:inline-block; min-width:54px; text-align:center; padding:2px 6px; border-radius:5px; font-size:0.74rem; font-weight:700; }}
  .m-get {{ background:#dbeafe; color:#1e40af; }}
  .m-post {{ background:#dcfce7; color:#166534; }}
  .m-put {{ background:#fef3c7; color:#92400e; }}
  .m-delete {{ background:#fee2e2; color:#991b1b; }}
  .meta-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:12px; }}
  .meta-box {{ background:#f8fafc; border:1px solid var(--border); border-radius:8px; padding:10px 12px; }}
  .meta-lbl {{ display:block; font-size:0.75rem; color:var(--muted); margin-bottom:4px; }}
  .code-block {{ background:#0f172a; color:#e2e8f0; padding:14px; border-radius:8px; overflow-x:auto; font-size:0.8rem; line-height:1.45; }}
  code {{ font-family:ui-monospace,Consolas,monospace; font-size:0.85em; }}
  @media print {{ body {{ background:#fff; }} .card,.kpi {{ box-shadow:none; }} }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Project Manager API — Performance Benchmark Report</h1>
      <div class="sub">
        Run <code>{html.escape(data['timestamp'])}</code> &bull;
        Target <code>{html.escape(data['host'])}</code> &bull;
        Steps: <strong>{', '.join(str(s['users']) + 'u' for s in steps)}</strong> &bull;
        Spawn rate: <strong>{data['spawn_rate']}/s</strong> &bull;
        Duration/step: <strong>{html.escape(data['duration'])}</strong>
      </div>
    </div>
    <div>{sla_badge}</div>
  </header>

  <section class="kpis">
    <div class="kpi">
      <div class="kpi-lbl">Peak Throughput</div>
      <div class="kpi-val">{peak.get('rps', 0.0):.2f} RPS</div>
      <div class="kpi-sub">At {peak.get('users', 0)} concurrent users</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Total Requests</div>
      <div class="kpi-val">{total_reqs:,}</div>
      <div class="kpi-sub">{total_fails:,} failures ({overall_fail_pct:.2f}%)</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Median Latency (p50)</div>
      <div class="kpi-val">{peak.get('p50', 0.0):.0f} ms</div>
      <div class="kpi-sub">Peak step ({peak.get('users', 0)} users)</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Tail Latency (p95 / p99)</div>
      <div class="kpi-val">{peak.get('p95', 0.0):.0f} / {peak.get('p99', 0.0):.0f} ms</div>
      <div class="kpi-sub">SLA p95 &le; {data['max_p95_ms']:.0f} ms</div>
    </div>
  </section>

  <section class="charts-grid">
    <div class="card">
      <div class="chart-head">
        <h2>Throughput vs. Concurrent Users</h2>
        <span class="legend"><span><i class="dot" style="background:#2563eb"></i>Requests/sec</span></span>
      </div>
      {_svg_step_rps_chart(steps)}
    </div>
    <div class="card">
      <div class="chart-head">
        <h2>Latency Percentiles Across Steps</h2>
        <span class="legend">
          <span><i class="dot" style="background:#10b981"></i>p50</span>
          <span><i class="dot" style="background:#f59e0b"></i>p95</span>
          <span><i class="dot" style="background:#6366f1"></i>p99</span>
        </span>
      </div>
      {_svg_step_latency_chart(steps, data['max_p95_ms'])}
    </div>
    <div class="card">
      <div class="chart-head">
        <h2>Peak Step Time-Series ({peak.get('users', 0)} Users)</h2>
        <span class="legend">
          <span><i class="dot" style="background:#2563eb"></i>RPS</span>
          <span><i class="dot" style="background:#10b981"></i>p50</span>
          <span><i class="dot" style="background:#f59e0b"></i>p95</span>
        </span>
      </div>
      {_svg_timeseries_chart(data.get('peak_history', []))}
    </div>
    <div class="card">
      <div class="chart-head">
        <h2>Per-Endpoint Latency ({peak.get('users', 0)} Users)</h2>
        <span class="legend">
          <span><i class="dot" style="background:#10b981"></i>p50</span>
          <span><i class="dot" style="background:#f59e0b"></i>p95</span>
        </span>
      </div>
      {_svg_endpoint_chart(data.get('peak_endpoints', []))}
    </div>
  </section>

  <section class="card">
    <h2>Step-Load Comparison</h2>
    <table>
      <thead>
        <tr>
          <th>Users</th><th>Requests</th><th>Failures</th><th>Fail %</th>
          <th>RPS</th><th>p50</th><th>p95</th><th>p99</th><th>Max</th><th>SLA</th>
        </tr>
      </thead>
      <tbody>{step_rows}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>Per-Endpoint Breakdown ({peak.get('users', 0)} Concurrent Users)</h2>
    <table>
      <thead>
        <tr>
          <th>Method</th><th>Endpoint</th><th>Requests</th><th>Failures</th>
          <th>RPS</th><th>Avg</th><th>p50</th><th>p95</th><th>p99</th><th>Max</th>
        </tr>
      </thead>
      <tbody>{ep_rows}</tbody>
    </table>
  </section>

  {db_section}
</div>
</body>
</html>
"""


def _load_from_run_dir(run_dir: Path) -> dict[str, Any]:
    summary_md = (run_dir / "summary.md").read_text(encoding="utf-8") if (run_dir / "summary.md").exists() else ""

    def _extract(pattern: str, default: str = "") -> str:
        m = re.search(pattern, summary_md)
        return m.group(1).strip() if m else default

    timestamp = _extract(r"# Performance Benchmark Report \(([^)]+)\)", run_dir.name.replace("run_", ""))
    host = _extract(r"\*\*Target Host:\*\* `([^`]+)`", "http://127.0.0.1:8000")
    spawn_rate = _to_int(_extract(r"\*\*Spawn Rate:\*\* (\d+)", "5"), 5)
    duration = _extract(r"\*\*Duration per Step:\*\* ([^\r\n]+)", "1m")
    max_p95_ms = _to_float(_extract(r"max p95 = ([0-9.]+)ms", "500"), 500.0)
    db_before = _extract(r"\*\*Row counts before:\*\* `([^`]+)`")
    db_after = _extract(r"\*\*Row counts after:\*\* `([^`]+)`")

    docker_m = re.search(r"### Container Stats Snapshot\s*```text\s*(.*?)```", summary_md, re.S)
    docker_stats = docker_m.group(1).strip() if docker_m else ""
    explain_m = re.search(r"### Index Verification \(EXPLAIN ANALYZE\)\s*```text\s*(.*?)```", summary_md, re.S)
    explain_output = explain_m.group(1).strip() if explain_m else ""

    sla_by_users: dict[int, str] = {}
    for line in summary_md.splitlines():
        m = re.match(r"^\|\s*(\d+)\s*\|.*\|\s*(PASS|FAIL)\s*\|$", line.strip())
        if m:
            sla_by_users[int(m.group(1))] = m.group(2)

    csv_files = sorted(
        run_dir.glob("step_*u_stats.csv"),
        key=lambda p: int(re.search(r"step_(\d+)u_stats\.csv", p.name).group(1)),
    )
    steps: list[dict[str, Any]] = []
    peak_endpoints: list[dict[str, Any]] = []
    peak_history: list[dict[str, float]] = []

    for csv_path in csv_files:
        users = int(re.search(r"step_(\d+)u_stats\.csv", csv_path.name).group(1))
        endpoints, agg = _read_stats_csv(csv_path)
        if not agg:
            continue
        reqs = agg["requests"]
        fails = agg["failures"]
        fail_pct = f"{(fails / reqs * 100.0):.2f}%" if reqs else "0%"
        steps.append(
            {
                "users": users,
                "requests": reqs,
                "failures": fails,
                "fail_pct": fail_pct,
                "rps": agg["rps"],
                "p50": agg["p50"],
                "p95": agg["p95"],
                "p99": agg["p99"],
                "max": agg["max"],
                "sla": sla_by_users.get(users, "PASS" if agg["p95"] <= max_p95_ms else "FAIL"),
            }
        )
        peak_endpoints = endpoints
        peak_history = _read_history_csv(run_dir / f"step_{users}u_stats_history.csv")

    return {
        "timestamp": timestamp,
        "host": host,
        "spawn_rate": spawn_rate,
        "duration": duration,
        "max_p95_ms": max_p95_ms,
        "steps": steps,
        "peak_endpoints": peak_endpoints,
        "peak_history": peak_history,
        "db_before": db_before,
        "db_after": db_after,
        "docker_stats": docker_stats,
        "explain_output": explain_output,
    }


def _load_from_meta(meta_path: Path) -> dict[str, Any]:
    meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    raw_dir = Path(meta["raw_dir"])
    steps: list[dict[str, Any]] = []
    peak_endpoints: list[dict[str, Any]] = []
    peak_history: list[dict[str, float]] = []

    for step_info in sorted(meta["steps"], key=lambda s: s["users"]):
        users = int(step_info["users"])
        csv_path = raw_dir / f"step_{users}u_stats.csv"
        if not csv_path.exists():
            continue
        endpoints, agg = _read_stats_csv(csv_path)
        if not agg:
            continue
        reqs = agg["requests"]
        fails = agg["failures"]
        fail_pct = f"{(fails / reqs * 100.0):.2f}%" if reqs else "0%"
        steps.append(
            {
                "users": users,
                "requests": reqs,
                "failures": fails,
                "fail_pct": fail_pct,
                "rps": agg["rps"],
                "p50": agg["p50"],
                "p95": agg["p95"],
                "p99": agg["p99"],
                "max": agg["max"],
                "sla": "PASS" if step_info.get("passed", True) else "FAIL",
            }
        )
        peak_endpoints = endpoints
        peak_history = _read_history_csv(raw_dir / f"step_{users}u_stats_history.csv")

    return {
        "timestamp": meta["timestamp"],
        "host": meta["host"],
        "spawn_rate": meta["spawn_rate"],
        "duration": meta["duration"],
        "max_p95_ms": float(meta["max_p95_ms"]),
        "steps": steps,
        "peak_endpoints": peak_endpoints,
        "peak_history": peak_history,
        "db_before": meta.get("db_before", ""),
        "db_after": meta.get("db_after", ""),
        "docker_stats": meta.get("docker_stats", ""),
        "explain_output": meta.get("explain_output", ""),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a single-file HTML performance report.")
    parser.add_argument("--meta-json", type=Path, help="Metadata JSON written by run_benchmark.ps1")
    parser.add_argument("--from-run-dir", type=Path, help="Existing reports/run_* directory")
    parser.add_argument("--output", type=Path, required=True, help="Output HTML file path")
    args = parser.parse_args()

    if args.meta_json:
        data = _load_from_meta(args.meta_json)
    elif args.from_run_dir:
        data = _load_from_run_dir(args.from_run_dir)
    else:
        raise SystemExit("Provide either --meta-json or --from-run-dir")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(_render_html(data), encoding="utf-8")
    print(f"Report generated: {args.output}")


if __name__ == "__main__":
    main()
