import os
import random
import uuid
from locust import FastHttpUser, between, events, task

TASK_STATUSES = ("ToDo", "InProgress", "Done")
_WAIT_MIN = float(os.getenv("PERF_WAIT_MIN", "1"))
_WAIT_MAX = float(os.getenv("PERF_WAIT_MAX", "3"))


class ProjectManagerUser(FastHttpUser):
    wait_time = between(_WAIT_MIN, _WAIT_MAX)

    def on_start(self):
        self.headers = {}
        self.project_id = None
        self.task_ids: list[int] = []

        email = f"load_{uuid.uuid4().hex}@example.com"
        password = "LoadTest-Only-123!"

        signup = self.client.post(
            "/signup",
            json={
                "name": "Load Test User",
                "email": email,
                "password": password,
            },
            name="/signup",
        )
        if signup.status_code not in (200, 201):
            self.environment.runner.quit()
            return

        login = self.client.post(
            "/login",
            json={"email": email, "password": password},
            name="/login",
        )
        if login.status_code != 200:
            self.environment.runner.quit()
            return

        token = login.json()["access_token"]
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
            self.environment.runner.quit()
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
    """Optionally fail the run when SLA thresholds are breached."""
    enforce = os.getenv("PERF_ENFORCE_SLA", "").strip().lower() in ("1", "true", "yes")
    if not enforce:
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
