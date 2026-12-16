# Project Manager

A full-stack project and task management application built with FastAPI, SQLAlchemy, SQLite, and a plain HTML/CSS/JavaScript frontend.

Users can register, sign in, create projects, and manage tasks on a Kanban-style board.

## Features

- User registration and login
- JWT-based authentication
- Password hashing with bcrypt
- Create, view, edit, and delete projects
- Create, view, edit, and delete tasks
- Task statuses: To Do, In Progress, and Done
- Optional task due dates
- SQLite database storage
- Interactive FastAPI API documentation
- Locust load-testing configuration

## Tech Stack

- Python 3.12+
- FastAPI
- Uvicorn
- SQLAlchemy
- SQLite
- Pydantic
- python-jose
- Passlib
- bcrypt
- HTML, CSS, and JavaScript
- Docker and Docker Compose
- Locust

## Project Structure

```text
project_manager/
|-- main.py
|-- compose.yml
|-- Dockerfile
|-- app.db
|-- project_management/
|   |-- auth.py
|   |-- database.py
|   |-- models.py
|   |-- schemas.py
|   |-- requirements.txt
|   |-- frontend/
|   |   |-- index.html
|   |   |-- signup.html
|   |   |-- dashboard.html
|   |   `-- project.html
|   |-- routes/
|   |   |-- users.py
|   `-- static/
|       `-- styles.css
`-- testing/
    `-- locustfile.py
```

## Prerequisites

Choose one setup method:

- Python 3.12 or newer
- Docker Desktop with Docker Compose

## Run Locally on Windows

Open PowerShell in the project root and run:

```powershell
cd C:\Users\mohamed_rizwan\Desktop\projects

py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install `
  bcrypt==4.0.1 `
  cryptography==49.0.0 `
  fastapi==0.138.2 `
  email-validator==2.3.0 `
  psycopg2-binary==2.9.12 `
  pydantic==2.13.4 `
  pydantic-core==2.46.4 `
  python-jose==3.5.0 `
  python-multipart==0.0.32 `
  SQLAlchemy==2.0.51 `
  uvicorn==0.49.0 `
  passlib==1.9.6

python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Then open:

- Application: http://127.0.0.1:8000
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc

Stop the server with `Ctrl+C`.

To deactivate the virtual environment:

```powershell
deactivate
```

> The existing `project_management/requirements.txt` is UTF-16 encoded and does not list `passlib`. The direct installation command above works around both issues.

## Run with Docker

Start Docker Desktop, then run:

```powershell
cd C:\Users\mohamed_rizwan\Desktop\projects
docker compose up --build
```

Open http://localhost:8000.

Stop and remove the containers:

```powershell
docker compose down
```

Stop containers and remove built images:

```powershell
docker compose down --rmi local
```

The Docker setup exposes port `8000` and starts Uvicorn with:

```text
uvicorn main:app --host 0.0.0.0 --port 8000
```

## API Overview

All project and task routes require a JWT Bearer token.

### Authentication

| Method | Endpoint | Description |
|---|---|---|
| POST | `/signup` | Register a user |
| POST | `/login` | Obtain a JWT access token |
| DELETE | `/logout` | Return a cleared-token response |
| GET | `/me` | Return the authenticated user |

Example login request:

```json
{
  "email": "user@example.com",
  "password": "StrongPassword123!"
}
```

Example authentication header:

```text
Authorization: Bearer YOUR_ACCESS_TOKEN
```

### Projects

| Method | Endpoint | Description |
|---|---|---|
| POST | `/projects` | Create a project |
| GET | `/projects` | List projects owned by the authenticated user |
| GET | `/projects/{project_id}` | Get a project |
| PUT | `/projects/{project_id}` | Update a project |
| DELETE | `/projects/{project_id}` | Delete a project and its tasks |

Project request body:

```json
{
  "title": "Website Refresh",
  "description": "Update the public website"
}
```

### Tasks

| Method | Endpoint | Description |
|---|---|---|
| POST | `/projects/{project_id}/tasks` | Create a task |
| GET | `/projects/{project_id}/tasks` | List tasks in a project |
| GET | `/projects/{project_id}/tasks/{task_id}` | Get a task |
| PUT | `/projects/{project_id}/tasks/{task_id}` | Update a task |
| DELETE | `/projects/{project_id}/tasks/{task_id}` | Delete a task |

Task request body:

```json
{
  "title": "Create login page",
  "description": "Build the authentication interface",
  "status": "InProgress",
  "due_date": "2026-12-31T18:00:00"
}
```

Supported task statuses are `ToDo`, `InProgress`, and `Done`.

## Database

The application uses SQLAlchemy with SQLite:

```text
sqlite:///app.db
```

The database file is created as `app.db` in the project root. Tables are created automatically when [main.py](main.py) starts.

The main entities are:

- `User`
- `Project`
- `Task`

Projects belong to users. Tasks belong to projects. Deleting a project removes its tasks through an ORM cascade.

## Load Testing

Install Locust and run the test from the project root:

```powershell
python -m pip install locust
locust -f testing\locustfile.py --host http://127.0.0.1:8000
```

Open http://localhost:8089, set the number of users and spawn rate, and start the test.

The load test creates a unique user, signs in, creates a project, and exercises project/task list and task creation endpoints.

> Load tests create records in `app.db`. Use a separate database or disposable environment if needed.

## Configuration Notes

- The frontend API URL is hardcoded to `http://localhost:8000`.
- CORS allows all origins, methods, and headers.
- The JWT secret and token-expiry settings are currently stored in [project_management/auth.py](project_management/auth.py).
- Access tokens expire after 30 minutes.
- The JWT secret and database configuration should be moved to environment variables before deployment.
- The frontend HTML pages are not currently registered as FastAPI routes. [main.py](main.py) only exposes the root page directly; static assets are mounted under `/static`.

## Troubleshooting

### Docker daemon is unavailable

Start Docker Desktop and wait until it reports that Docker Engine is running, then retry:

```powershell
docker compose up --build
```

### `ModuleNotFoundError: No module named 'passlib'`

Install it in the active virtual environment:

```powershell
python -m pip install passlib
```

### Port 8000 is already in use

Stop the process using port `8000`, or start Uvicorn on another port:

```powershell
python -m uvicorn main:app --reload --port 8001
```

If you change the port, update the `API`/fetch URLs in the frontend JavaScript.
