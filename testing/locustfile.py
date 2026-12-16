
import uuid
from locust import HttpUser, task, between


class ProjectManagerUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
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

    @task(3)
    def list_projects(self):
        self.client.get(
            "/projects",
            headers=self.headers,
            name="/projects [list]",
        )

    @task(5)
    def create_task(self):
        self.client.post(
            f"/projects/{self.project_id}/tasks",
            headers=self.headers,
            json={
                "title": "Load Test Task",
                "description": "Performance test",
                "status": "ToDo",
            },
            name="/tasks [create]",
        )

    @task(3)
    def list_tasks(self):
        self.client.get(
            f"/projects/{self.project_id}/tasks",
            headers=self.headers,
            name="/tasks [list]",
        )
