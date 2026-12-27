from __future__ import annotations

import argparse
import csv
import html
import math
import os
import random
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from locust import FastHttpUser, between, events, task

TASK_STATUSES = ("ToDo", "InProgress", "Done")
_WAIT_MIN = float(os.getenv("PERF_WAIT_MIN", "1"))
_WAIT_MAX = float(os.getenv("PERF_WAIT_MAX", "3"))

TOKENS = Path("testing/tokens.txt").read_text().splitlines()


class ProjectManagerUser(FastHttpUser):
    wait_time = between(_WAIT_MIN, _WAIT_MAX)

    def on_start(self):
        self.headers = {}
        self.project_id = None
        self.task_ids: list[int] = []

        token = TOKENS[self.environment.runner.user_count % len(TOKENS)]
        self.headers = {"Authorization": f"Bearer {token}"}

        project = self.client.post(
            "/projects",
            headers=self.headers,
            json={
                "title": "Load Test Project",
                "description": "Created by Locust",
            },
            name="/projects [create]",
        )
        if project.status_code not in (200, 201):
            self.stop()
            return

        self.project_id = project.json()["id"]

    @task(2)
    def get_me(self):
        self.client.get("/me", headers=self.headers, name="/me")

    @task(3)
    def list_projects(self):
        self.client.get("/projects", headers=self.headers, name="/projects [list]")

    @task(2)
    def get_project(self):
        if self.project_id is None:
            return
        self.client.get(
            f"/projects/{self.project_id}",
            headers=self.headers,
            name="/projects/{id} [get]",
        )

    @task(1)
    def project_lifecycle(self):
        created = self.client.post(
            "/projects",
            headers=self.headers,
            json={
                "title": f"Temp Project {uuid.uuid4().hex[:8]}",
                "description": "Temporary lifecycle test",
            },
            name="/projects [create]",
        )
        if created.status_code not in (200, 201):
            return

        temp_id = created.json()["id"]
        self.client.put(
            f"/projects/{temp_id}",
            headers=self.headers,
            json={
                "title": "Updated Temp Project",
                "description": "Updated by Locust",
            },
            name="/projects/{id} [update]",
        )
        self.client.delete(
            f"/projects/{temp_id}",
            headers=self.headers,
            name="/projects/{id} [delete]",
        )

    @task(5)
    def create_task(self):
        if self.project_id is None:
            return
        resp = self.client.post(
            f"/projects/{self.project_id}/tasks",
            headers=self.headers,
            json={
                "title": f"Load Test Task {uuid.uuid4().hex[:6]}",
                "description": "Performance test",
                "status": "ToDo",
            },
            name="/tasks [create]",
        )
        if resp.status_code in (200, 201):
            task_id = resp.json().get("id")
            if task_id is not None:
                self.task_ids.append(task_id)
                if len(self.task_ids) > 25:
                    self.task_ids.pop(0)

    @task(4)
    def list_tasks(self):
        if self.project_id is None:
            return
        self.client.get(
            f"/projects/{self.project_id}/tasks",
            headers=self.headers,
            name="/tasks [list]",
        )

    @task(2)
    def get_task(self):
        if self.project_id is None or not self.task_ids:
            self.list_tasks()
            return
        task_id = random.choice(self.task_ids)
        self.client.get(
            f"/projects/{self.project_id}/tasks/{task_id}",
            headers=self.headers,
            name="/tasks/{id} [get]",
        )

    @task(2)
    def update_task(self):
        if self.project_id is None or not self.task_ids:
            self.create_task()
            return
        task_id = random.choice(self.task_ids)
        self.client.put(
            f"/projects/{self.project_id}/tasks/{task_id}",
            headers=self.headers,
            json={
                "title": "Updated Load Test Task",
                "description": "Updated by Locust",
                "status": random.choice(TASK_STATUSES),
            },
            name="/tasks/{id} [update]",
        )

    @task(1)
    def delete_task(self):
        if self.project_id is None or len(self.task_ids) < 2:
            return
        task_id = self.task_ids.pop(0)
        self.client.delete(
            f"/projects/{self.project_id}/tasks/{task_id}",
            headers=self.headers,
            name="/tasks/{id} [delete]",
        )


@events.quitting.add_listener
def enforce_sla(environment, **kwargs):
    """Fail the Locust run when PERF_ENFORCE_SLA is set and thresholds are breached."""
    if os.getenv("PERF_ENFORCE_SLA", "").strip().lower() not in ("1", "true", "yes"):
        return

    total = environment.stats.total
    max_fail_ratio = float(os.getenv("PERF_MAX_FAIL_RATIO", "0.01"))
    max_p95_ms = float(os.getenv("PERF_MAX_P95_MS", "500"))
    min_rps = float(os.getenv("PERF_MIN_RPS", "0"))

    p95 = total.get_response_time_percentile(0.95) or 0.0
    fail_ratio = total.fail_ratio
    rps = total.total_rps

    failures: list[str] = []
    if total.num_requests == 0:
        failures.append("no requests were completed")
    if fail_ratio > max_fail_ratio:
        failures.append(f"fail_ratio={fail_ratio:.4f} > {max_fail_ratio:.4f}")
    if p95 > max_p95_ms:
        failures.append(f"p95={p95:.1f}ms > {max_p95_ms:.1f}ms")
    if min_rps > 0 and rps < min_rps:
        failures.append(f"rps={rps:.2f} < {min_rps:.2f}")

    if failures:
        print(f"[SLA FAILED] {'; '.join(failures)}")
        environment.process_exit_code = 1
    else:
        print(
            f"[SLA PASSED] requests={total.num_requests} fail_ratio={fail_ratio:.4f} "
            f"p95={p95:.1f}ms rps={rps:.2f}"
        )


# ---------------------------------------------------------------------------
# Unit & Query-Count Regression Tests (run with: pytest testing/locustfile.py)
# ---------------------------------------------------------------------------


@contextmanager
def _sqlite_test_db():
    import pytest
    import sqlalchemy as sa
    from sqlalchemy import event
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    root_dir = str(Path(__file__).resolve().parent.parent)
    if root_dir not in sys.path:
        sys.path.insert(0, root_dir)
    os.environ.setdefault("DATABASE_URL", "postgresql+psycopg2://test:test@localhost:5432/test")
    from project_management.models import Base

    engine = sa.create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionTesting = sessionmaker(
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        bind=engine,
    )

    executed_sql: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _track_sql(conn, cursor, statement, parameters, context, executemany):
        executed_sql.append(statement)

    db = SessionTesting()
    try:
        yield db, SessionTesting, executed_sql, pytest
    finally:
        db.close()
        engine.dispose()


def test_jwt_uid_avoids_db_lookup_and_supports_legacy_tokens(monkeypatch):
    with _sqlite_test_db() as (db, SessionTesting, executed_sql, _):
        from project_management import auth
        from project_management.routes import users as routes
        from project_management.schemas import LoginRequest, UserCreate, UserOut

        monkeypatch.setattr(auth, "SessionLocal", SessionTesting)

        created = routes.create_user(
            UserCreate(name="Alice", email="alice@example.com", password="Secret123!"),
            db=db,
        )
        UserOut.model_validate(created)

        token_resp = routes.Login_User(
            LoginRequest(email="alice@example.com", password="Secret123!"),
            db=db,
        )
        token = token_resp["access_token"]

        executed_sql.clear()
        uid = auth.get_current_user_id(token)
        assert uid == created.id
        assert executed_sql == []

        legacy_token = auth.create_access_token({"sub": "alice@example.com"})
        executed_sql.clear()
        fallback_uid = auth.get_current_user_id(legacy_token)
        assert fallback_uid == created.id
        assert len(executed_sql) == 1


def test_project_and_task_crud_and_query_counts():
    with _sqlite_test_db() as (db, _, executed_sql, pytest):
        from fastapi import HTTPException
        from project_management.routes import users as routes
        from project_management.schemas import ProjectCreate, ProjectOut, TaskCreate, TaskOut, UserCreate

        user = routes.create_user(
            UserCreate(name="Bob", email="bob@example.com", password="Secret123!"),
            db=db,
        )
        other = routes.create_user(
            UserCreate(name="Eve", email="eve@example.com", password="Secret123!"),
            db=db,
        )

        executed_sql.clear()
        project = routes.create_project(
            ProjectCreate(title="Perf Project", description="Desc"),
            db=db,
            current_user_id=user.id,
        )
        ProjectOut.model_validate(project)
        assert project.id is not None and project.created_at is not None
        assert len(executed_sql) == 1

        executed_sql.clear()
        updated_project = routes.update_project(
            project.id,
            ProjectCreate(title="Perf Project v2", description="Updated"),
            db=db,
            current_user_id=user.id,
        )
        assert updated_project.title == "Perf Project v2"
        assert updated_project.created_at == project.created_at
        assert len(executed_sql) == 2

        t1 = routes.create_task(
            project.id,
            TaskCreate(title="Task 1", description="A", status="ToDo"),
            db=db,
            current_user_id=user.id,
        )
        routes.create_task(
            project.id,
            TaskCreate(title="Task 2", description="B", status="InProgress"),
            db=db,
            current_user_id=user.id,
        )
        TaskOut.model_validate(t1)
        assert t1.created_at is not None

        executed_sql.clear()
        fetched = routes.get_task(project.id, t1.id, db=db, current_user_id=user.id)
        assert fetched.id == t1.id
        assert len(executed_sql) == 1

        executed_sql.clear()
        updated_task = routes.update_task(
            project.id,
            t1.id,
            TaskCreate(title="Task 1 Done", description="A", status="Done"),
            db=db,
            current_user_id=user.id,
        )
        assert updated_task.status == "Done"
        assert len(executed_sql) == 2

        with pytest.raises(HTTPException) as exc:
            routes.get_task(project.id, t1.id, db=db, current_user_id=other.id)
        assert exc.value.status_code == 404

        res = routes.delete_task(project.id, t1.id, db=db, current_user_id=user.id)
        assert res == {"detail": "Task deleted"}

        executed_sql.clear()
        del_res = routes.delete_project(project.id, db=db, current_user_id=user.id)
        assert del_res == {"detail": "Project deleted"}
        assert len(executed_sql) == 3
        assert not any(
            sql.lstrip().upper().startswith("SELECT") and "FROM tasks" in sql
            for sql in executed_sql
        )


# ---------------------------------------------------------------------------
# Single-File HTML + SVG Report Generation & Automated Step-Load Runner
# ---------------------------------------------------------------------------


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return default if val in (None, "", "N/A") else float(val)
    except (TypeError, ValueError):
        return default


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return default if val in (None, "", "N/A") else int(float(val))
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
                    "rps": _to_float(row.get("Requests/s")),
                    "p50": _to_float(row.get("50%")),
                    "p95": _to_float(row.get("95%")),
                }
            )
    return points


def _nice_max(value: float, min_cap: float = 10.0) -> float:
    if value <= 0:
        return min_cap
    base = 10 ** math.floor(math.log10(value))
    for mult in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if mult * base >= value * 1.08:
            return mult * base
    return 10 * base


def _svg_step_rps_chart(steps: list[dict[str, Any]]) -> str:
    w, h = 540, 260
    pad_l, pad_r, pad_t, pad_b = 58, 24, 24, 42
    cw, ch = w - pad_l - pad_r, h - pad_t - pad_b
    max_y = _nice_max(max((s["rps"] for s in steps), default=10.0), 10.0)
    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Throughput RPS">']
    for i in range(5):
        y = pad_t + ch * (i / 4)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" class="axis-txt">{max_y * (1 - i / 4):.0f}</text>')

    slot_w = cw / max(1, len(steps))
    bar_w = min(68.0, slot_w * 0.52)
    pts: list[str] = []
    for idx, s in enumerate(steps):
        cx = pad_l + slot_w * (idx + 0.5)
        bh = (s["rps"] / max_y) * ch if max_y else 0
        by = pad_t + ch - bh
        pts.append(f"{cx:.1f},{by:.1f}")
        parts.append(f'<rect x="{cx - bar_w / 2:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="6" fill="#2563eb" opacity="0.88"/>')
        parts.append(f'<text x="{cx:.1f}" y="{max(pad_t + 12, by - 6):.1f}" text-anchor="middle" class="val-txt">{s["rps"]:.1f} RPS</text>')
        parts.append(f'<text x="{cx:.1f}" y="{h - 14}" text-anchor="middle" class="axis-txt">{s["users"]} users</text>')

    if len(pts) > 1:
        parts.append(f'<polyline fill="none" stroke="#1e40af" stroke-width="2.5" points="{" ".join(pts)}"/>')
        for pt in pts:
            xs, ys = pt.split(",")
            parts.append(f'<circle cx="{xs}" cy="{ys}" r="4" fill="#1e40af" stroke="#fff" stroke-width="1.5"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ch}" x2="{w - pad_r}" y2="{pad_t + ch}" stroke="#94a3b8"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_step_latency_chart(steps: list[dict[str, Any]], max_p95_sla: float) -> str:
    w, h = 540, 260
    pad_l, pad_r, pad_t, pad_b = 58, 24, 24, 42
    cw, ch = w - pad_l - pad_r, h - pad_t - pad_b
    max_y = _nice_max(max([s["p99"] for s in steps] + [s["p95"] for s in steps] + [max_p95_sla], default=100.0), 50.0)
    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Latency Percentiles">']
    for i in range(5):
        y = pad_t + ch * (i / 4)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" class="axis-txt">{max_y * (1 - i / 4):.0f}ms</text>')

    if 0 < max_p95_sla <= max_y:
        sla_y = pad_t + ch - (max_p95_sla / max_y) * ch
        parts.append(f'<line x1="{pad_l}" y1="{sla_y:.1f}" x2="{w - pad_r}" y2="{sla_y:.1f}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="5,4"/>')
        parts.append(f'<text x="{w - pad_r}" y="{sla_y - 5:.1f}" text-anchor="end" class="sla-txt">p95 SLA ({max_p95_sla:.0f}ms)</text>')

    slot_w = cw / max(1, len(steps))
    group_w = min(110.0, slot_w * 0.68)
    bw = group_w / 3 - 3
    for idx, s in enumerate(steps):
        gx = pad_l + slot_w * (idx + 0.5) - group_w / 2
        for si, (key, color) in enumerate((("p50", "#10b981"), ("p95", "#f59e0b"), ("p99", "#6366f1"))):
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
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 6}" y="{y + 4:.1f}" text-anchor="end" class="axis-txt" fill="#2563eb">{max_rps * (1 - i / 4):.0f}</text>')
        parts.append(f'<text x="{w - pad_r + 6}" y="{y + 4:.1f}" text-anchor="start" class="axis-txt" fill="#f59e0b">{max_lat * (1 - i / 4):.0f}ms</text>')

    def _pts(key: str, ymax: float) -> str:
        return " ".join(
            f"{pad_l + (p['elapsed'] / max_t) * cw:.1f},{pad_t + ch - ((p[key] / ymax) * ch if ymax else 0):.1f}"
            for p in history
        )

    parts.append(f'<polyline fill="none" stroke="#2563eb" stroke-width="2.4" points="{_pts("rps", max_rps)}"/>')
    parts.append(f'<polyline fill="none" stroke="#f59e0b" stroke-width="2" points="{_pts("p95", max_lat)}"/>')
    parts.append(f'<polyline fill="none" stroke="#10b981" stroke-width="2" points="{_pts("p50", max_lat)}"/>')
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        parts.append(f'<text x="{pad_l + frac * cw:.1f}" y="{h - 14}" text-anchor="middle" class="axis-txt">{max_t * frac:.0f}s</text>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ch}" x2="{w - pad_r}" y2="{pad_t + ch}" stroke="#94a3b8"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_endpoint_chart(endpoints: list[dict[str, Any]]) -> str:
    sorted_ep = sorted(endpoints, key=lambda e: e["p95"], reverse=True)
    row_h, pad_l, pad_r, pad_t, pad_b, w = 26, 175, 56, 14, 24, 540
    h = pad_t + pad_b + max(1, len(sorted_ep)) * row_h
    cw = w - pad_l - pad_r
    max_x = _nice_max(max((e["p95"] for e in sorted_ep), default=50.0), 50.0)
    parts = [f'<svg viewBox="0 0 {w} {h}" class="chart-svg" role="img" aria-label="Per-Endpoint Latency">']
    for i in range(5):
        x = pad_l + cw * (i / 4)
        parts.append(f'<line x1="{x:.1f}" y1="{pad_t}" x2="{x:.1f}" y2="{h - pad_b}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{x:.1f}" y="{h - 7}" text-anchor="middle" class="axis-txt">{max_x * (i / 4):.0f}ms</text>')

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
    # Highest user count (used for the latency cards and the per-endpoint views).
    peak = max(steps, key=lambda s: s["users"]) if steps else {}
    # CHANGED: step with the highest throughput (used for the Peak Throughput card).
    best = max(steps, key=lambda s: s["rps"]) if steps else {}
    total_reqs = sum(s["requests"] for s in steps)
    total_fails = sum(s["failures"] for s in steps)
    fail_pct = (total_fails / total_reqs * 100.0) if total_reqs else 0.0
    all_pass = bool(steps) and all(s["sla"] == "PASS" for s in steps)
    sla_badge = '<span class="badge badge-pass">ALL SLAS PASSED</span>' if all_pass else '<span class="badge badge-fail">SLA VIOLATION</span>'

    step_rows = "\n".join(
        f"<tr><td><strong>{s['users']}</strong></td><td>{s['requests']:,}</td><td>{s['failures']:,}</td>"
        f"<td>{s['fail_pct']}</td><td><strong>{s['rps']:.2f}</strong></td><td>{s['p50']:.0f} ms</td>"
        f"<td>{s['p95']:.0f} ms</td><td>{s['p99']:.0f} ms</td><td>{s['max']:.1f} ms</td>"
        f"<td><span class=\"pill {'pill-pass' if s['sla'] == 'PASS' else 'pill-fail'}\">{s['sla']}</span></td></tr>"
        for s in steps
    )
    ep_rows = "\n".join(
        f"<tr><td><span class=\"method m-{ep['type'].lower()}\">{html.escape(ep['type'] or 'HTTP')}</span></td>"
        f"<td><code>{html.escape(ep['name'])}</code></td><td>{ep['requests']:,}</td><td>{ep['failures']:,}</td>"
        f"<td>{ep['rps']:.2f}</td><td>{ep['avg']:.1f} ms</td><td><strong>{ep['p50']:.0f} ms</strong></td>"
        f"<td>{ep['p95']:.0f} ms</td><td>{ep['p99']:.0f} ms</td><td>{ep['max']:.1f} ms</td></tr>"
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
          {f'<h3>Container Snapshot (sampled during the last step)</h3><pre class="code-block">{html.escape(data["docker_stats"])}</pre>' if data.get("docker_stats") else ''}
          {f'<h3>Index Verification (EXPLAIN ANALYZE)</h3><pre class="code-block">{html.escape(data["explain_output"])}</pre>' if data.get("explain_output") else ''}
        </section>"""

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Performance Benchmark Report — {html.escape(data['timestamp'])}</title>
<style>
  :root{{--bg:#f8fafc;--card:#fff;--ink:#0f172a;--muted:#475569;--border:#e2e8f0}}
  *{{box-sizing:border-box}} body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--ink);line-height:1.5}}
  .wrap{{max-width:1180px;margin:0 auto;padding:28px 20px 48px}}
  header{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:22px}}
  h1{{margin:0 0 6px;font-size:1.65rem}} h2{{margin:0 0 14px;font-size:1.15rem}} h3{{margin:18px 0 8px;font-size:.95rem;color:var(--muted)}}
  .sub{{color:var(--muted);font-size:.9rem}} .badge{{display:inline-block;padding:7px 14px;border-radius:999px;font-weight:700;font-size:.82rem}}
  .badge-pass{{background:#dcfce7;color:#166534;border:1px solid #86efac}} .badge-fail{{background:#fee2e2;color:#991b1b;border:1px solid #fca5a5}}
  .kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px;margin-bottom:20px}}
  .kpi,.card{{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:18px 20px;box-shadow:0 1px 2px rgba(15,23,42,.04);margin-bottom:18px}}
  .kpi{{padding:16px 18px;margin-bottom:0}} .kpi-lbl{{font-size:.78rem;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}}
  .kpi-val{{font-size:1.65rem;font-weight:700;margin:4px 0 2px}} .kpi-sub{{font-size:.82rem;color:var(--muted)}}
  .charts-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:18px;margin-bottom:20px}} .charts-grid .card{{margin-bottom:0}}
  .chart-head{{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px}} .chart-head h2{{margin:0;font-size:1.05rem}}
  .legend{{display:flex;gap:12px;font-size:.78rem;color:var(--muted);flex-wrap:wrap}} .dot{{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px;vertical-align:middle}}
  .chart-svg{{width:100%;height:auto;display:block}} .axis-txt{{font-size:11px;fill:#64748b}} .val-txt{{font-size:11px;font-weight:700;fill:#1e3a8a}}
  .mini-txt{{font-size:10px;fill:#334155;font-weight:600}} .ep-txt{{font-size:11px;fill:#1e293b;font-family:ui-monospace,Consolas,monospace}} .sla-txt{{font-size:10px;fill:#dc2626;font-weight:700}}
  table{{width:100%;border-collapse:collapse;font-size:.88rem}} th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid var(--border)}}
  th{{font-size:.76rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);background:#f8fafc}}
  .pill{{padding:2px 9px;border-radius:999px;font-size:.75rem;font-weight:700}} .pill-pass{{background:#dcfce7;color:#166534}} .pill-fail{{background:#fee2e2;color:#991b1b}}
  .method{{display:inline-block;min-width:54px;text-align:center;padding:2px 6px;border-radius:5px;font-size:.74rem;font-weight:700}}
  .m-get{{background:#dbeafe;color:#1e40af}} .m-post{{background:#dcfce7;color:#166534}} .m-put{{background:#fef3c7;color:#92400e}} .m-delete{{background:#fee2e2;color:#991b1b}}
  .meta-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}} .meta-box{{background:#f8fafc;border:1px solid var(--border);border-radius:8px;padding:10px 12px}}
  .meta-lbl{{display:block;font-size:.75rem;color:var(--muted);margin-bottom:4px}} .code-block{{background:#0f172a;color:#e2e8f0;padding:14px;border-radius:8px;overflow-x:auto;font-size:.8rem;line-height:1.45}}
  code{{font-family:ui-monospace,Consolas,monospace;font-size:.85em}} .empty-chart{{padding:48px 16px;text-align:center;color:var(--muted)}}
</style></head><body><div class="wrap">
<header><div><h1>Project Manager API — Performance Benchmark Report</h1>
<div class="sub">Run <code>{html.escape(data['timestamp'])}</code> &bull; Target <code>{html.escape(data['host'])}</code> &bull; Steps: <strong>{', '.join(str(s['users']) + 'u' for s in steps)}</strong> &bull; Spawn rate: <strong>{data['spawn_rate']}/s</strong> &bull; Duration/step: <strong>{html.escape(data['duration'])}</strong> &bull; Think time: <strong>{html.escape(str(data.get('wait', 'n/a')))}</strong></div></div>
<div>{sla_badge}</div></header>
<section class="kpis">
  <div class="kpi"><div class="kpi-lbl">Peak Throughput</div><div class="kpi-val">{best.get('rps', 0.0):.2f} RPS</div><div class="kpi-sub">At {best.get('users', 0)} concurrent users</div></div>
  <div class="kpi"><div class="kpi-lbl">Total Requests</div><div class="kpi-val">{total_reqs:,}</div><div class="kpi-sub">{total_fails:,} failures ({fail_pct:.2f}%)</div></div>
  <div class="kpi"><div class="kpi-lbl">Median Latency (p50)</div><div class="kpi-val">{peak.get('p50', 0.0):.0f} ms</div><div class="kpi-sub">Highest step ({peak.get('users', 0)} users)</div></div>
  <div class="kpi"><div class="kpi-lbl">Tail Latency (p95 / p99)</div><div class="kpi-val">{peak.get('p95', 0.0):.0f} / {peak.get('p99', 0.0):.0f} ms</div><div class="kpi-sub">SLA p95 &le; {data['max_p95_ms']:.0f} ms</div></div>
</section>
<section class="charts-grid">
  <div class="card"><div class="chart-head"><h2>Throughput vs. Concurrent Users</h2><span class="legend"><span><i class="dot" style="background:#2563eb"></i>Requests/sec</span></span></div>{_svg_step_rps_chart(steps)}</div>
  <div class="card"><div class="chart-head"><h2>Latency Percentiles Across Steps</h2><span class="legend"><span><i class="dot" style="background:#10b981"></i>p50</span><span><i class="dot" style="background:#f59e0b"></i>p95</span><span><i class="dot" style="background:#6366f1"></i>p99</span></span></div>{_svg_step_latency_chart(steps, data['max_p95_ms'])}</div>
  <div class="card"><div class="chart-head"><h2>Last Step Time-Series ({peak.get('users', 0)} Users)</h2><span class="legend"><span><i class="dot" style="background:#2563eb"></i>RPS</span><span><i class="dot" style="background:#10b981"></i>p50</span><span><i class="dot" style="background:#f59e0b"></i>p95</span></span></div>{_svg_timeseries_chart(data.get('peak_history', []))}</div>
  <div class="card"><div class="chart-head"><h2>Per-Endpoint Latency ({peak.get('users', 0)} Users)</h2><span class="legend"><span><i class="dot" style="background:#10b981"></i>p50</span><span><i class="dot" style="background:#f59e0b"></i>p95</span></span></div>{_svg_endpoint_chart(data.get('peak_endpoints', []))}</div>
</section>
<section class="card"><h2>Step-Load Comparison</h2><table><thead><tr><th>Users</th><th>Requests</th><th>Failures</th><th>Fail %</th><th>RPS</th><th>p50</th><th>p95</th><th>p99</th><th>Max</th><th>SLA</th></tr></thead><tbody>{step_rows}</tbody></table></section>
<section class="card"><h2>Per-Endpoint Breakdown ({peak.get('users', 0)} Concurrent Users)</h2><table><thead><tr><th>Method</th><th>Endpoint</th><th>Requests</th><th>Failures</th><th>RPS</th><th>Avg</th><th>p50</th><th>p95</th><th>p99</th><th>Max</th></tr></thead><tbody>{ep_rows}</tbody></table></section>
{db_section}
</div></body></html>"""


def _run_cmd_capture(args: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False)
        return proc.returncode, (proc.stdout or "").strip()
    except OSError:
        return 1, ""


_COUNT_SQL = (
    "SELECT 'users=' || (SELECT count(*) FROM users) || ', projects=' || "
    "(SELECT count(*) FROM projects) || ', tasks=' || (SELECT count(*) FROM tasks);"
)


def _psql(*extra: str) -> tuple[int, str]:
    return _run_cmd_capture([
        "docker", "compose", "exec", "-T", "db",
        "psql", "-U", "project_manager", "-d", "project_manager", *extra,
    ])


def _run_benchmark_cli(args: argparse.Namespace) -> int:
    if args.unit_only or args.with_unit:
        import pytest

        rc = pytest.main([__file__, "-v"])
        if rc != 0 or args.unit_only:
            return rc

    try:
        with urllib.request.urlopen(f"{args.host.rstrip('/')}/", timeout=5) as resp:
            if resp.status >= 500:
                raise RuntimeError(f"Unexpected status {resp.status}")
    except (urllib.error.URLError, RuntimeError) as exc:
        print(f"Server at {args.host} is not reachable ({exc}). Start it first (e.g. 'docker compose up --build -d web').")
        return 1

    steps = sorted({int(x.strip()) for x in args.steps.split(",") if x.strip()})
    if not steps:
        print("Provide at least one positive integer in --steps.")
        return 1

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / f"performance_report_{timestamp}.html"

    db_running = False
    db_before = db_after = docker_stats = explain_output = ""
    if not args.skip_db_checks:
        rc, services = _run_cmd_capture(["docker", "compose", "ps", "--status", "running", "--services"])
        if rc == 0 and "db" in services.splitlines():
            db_running = True
            if args.reset_db:
                # NEW: opt-in reset so every run starts from the same empty tables.
                # Only use this against a TEST database.
                print("Resetting database tables (--reset-db)...")
                _psql("-c", "TRUNCATE users, projects, tasks RESTART IDENTITY CASCADE;")
            _, db_before = _psql("-t", "-A", "-c", _COUNT_SQL)

    env = os.environ.copy()
    env["PERF_WAIT_MIN"] = str(args.wait_min)
    env["PERF_WAIT_MAX"] = str(args.wait_max)
    env["PERF_ENFORCE_SLA"] = "1"
    env["PERF_MAX_FAIL_RATIO"] = str(args.max_fail_ratio)
    env["PERF_MAX_P95_MS"] = str(args.max_p95_ms)
    env["PERF_MIN_RPS"] = str(args.min_rps)

    step_rows: list[dict[str, Any]] = []
    peak_endpoints: list[dict[str, Any]] = []
    peak_history: list[dict[str, float]] = []
    any_failed = False

    with tempfile.TemporaryDirectory(prefix=f"pm_bench_{timestamp}_") as tmp:
        raw_dir = Path(tmp)
        for users in steps:
            prefix = raw_dir / f"step_{users}u"
            print(f"\n--- Running step: {users} users for {args.duration} (wait={args.wait_min}-{args.wait_max}s) ---")

            # CHANGED: Popen instead of run, so container stats can be sampled WHILE the load is running.
            # CHANGED: --reset-stats clears the numbers once all users have spawned (ramp-up is excluded).
            proc = subprocess.Popen(
                [
                    sys.executable, "-m", "locust", "-f", __file__,
                    "--host", args.host, "--headless",
                    "-u", str(users), "-r", str(args.spawn_rate), "-t", args.duration,
                    "--reset-stats",
                    "--csv", str(prefix),
                ],
                env=env,
            )

            samples: list[str] = []
            sample_this_step = db_running and users == steps[-1]
            while proc.poll() is None:
                time.sleep(5)
                if sample_this_step and proc.poll() is None:
                    _, snap = _run_cmd_capture([
                        "docker", "stats", "--no-stream", "--format",
                        "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}",
                    ])
                    if snap:
                        samples.append(snap)
            proc.wait()
            passed = proc.returncode == 0
            if not passed:
                any_failed = True
            if samples:
                docker_stats = samples[len(samples) // 2]  # a sample from the middle of the step

            stats_csv = Path(f"{prefix}_stats.csv")
            if stats_csv.exists():
                endpoints, agg = _read_stats_csv(stats_csv)
                if agg:
                    reqs, fails = agg["requests"], agg["failures"]
                    step_rows.append({
                        "users": users,
                        "requests": reqs,
                        "failures": fails,
                        "fail_pct": f"{(fails / reqs * 100.0):.2f}%" if reqs else "0%",
                        "rps": agg["rps"],
                        "p50": agg["p50"],
                        "p95": agg["p95"],
                        "p99": agg["p99"],
                        "max": agg["max"],
                        "sla": "PASS" if passed else "FAIL",
                    })
                    peak_endpoints = endpoints
                    peak_history = _read_history_csv(Path(f"{prefix}_stats_history.csv"))

            # NEW: stop at the first failing step to find the breaking point.
            if not passed and args.stop_on_fail:
                print(f"Stopping after the first failing step ({users} users) because of --stop-on-fail.")
                break

    if db_running:
        _, db_after = _psql("-t", "-A", "-c", _COUNT_SQL)
        explain_blocks = []
        for q in (
            "EXPLAIN ANALYZE SELECT id, email FROM users WHERE email = 'nonexistent@example.com';",
            "EXPLAIN ANALYZE SELECT id, title FROM projects WHERE owner_id = 1;",
            "EXPLAIN ANALYZE SELECT id, title FROM tasks WHERE project_id = 1;",
        ):
            _, out = _psql("-c", q)
            explain_blocks.append(f"> {q}\n{out}\n")
        explain_output = "\n".join(explain_blocks)

    report_html = _render_html({
        "timestamp": timestamp,
        "host": args.host,
        "spawn_rate": args.spawn_rate,
        "duration": args.duration,
        "wait": f"{args.wait_min:g} to {args.wait_max:g} s" if args.wait_max > 0 else "none (continuous requests)",
        "max_p95_ms": args.max_p95_ms,
        "steps": step_rows,
        "peak_endpoints": peak_endpoints,
        "peak_history": peak_history,
        "db_before": db_before,
        "db_after": db_after,
        "docker_stats": docker_stats,
        "explain_output": explain_output,
    })
    report_path.write_text(report_html, encoding="utf-8")
    print(f"\nSingle self-contained HTML report with graphs written to: {report_path}")
    return 1 if any_failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run unit tests and Locust step-load benchmarks.")
    parser.add_argument("--host", default="http://127.0.0.1:8000")
    # CHANGED defaults: more steps to find the breaking point, longer steps for stable numbers.
    parser.add_argument("--steps", default="50,100,200,400,800", help="Comma-separated user counts (e.g. 50,100,200)")
    parser.add_argument("--spawn-rate", type=int, default=20)
    parser.add_argument("--duration", default="3m", help="Per-step duration, e.g. 90s or 3m (ramp-up is excluded from stats)")
    parser.add_argument("--wait-min", type=float, default=0.0, help="Think time min (seconds). 0 = continuous requests")
    parser.add_argument("--wait-max", type=float, default=0.0, help="Think time max (seconds). Use 1 and 3 to model real users")
    parser.add_argument("--max-fail-ratio", type=float, default=0.01)
    parser.add_argument("--max-p95-ms", type=float, default=500.0)
    parser.add_argument("--min-rps", type=float, default=0.0)
    parser.add_argument("--output-dir", default="reports")
    parser.add_argument("--skip-db-checks", action="store_true")
    parser.add_argument("--reset-db", action="store_true", help="TRUNCATE users/projects/tasks before the run (TEST database only)")
    parser.add_argument("--stop-on-fail", action="store_true", help="Stop at the first step that breaks the SLA")
    parser.add_argument("--unit-only", action="store_true", help="Run only pytest regression checks")
    parser.add_argument("--with-unit", action="store_true", help="Run pytest checks before benchmarking")
    raise SystemExit(_run_benchmark_cli(parser.parse_args()))
