# Project Manager

A full-stack project and task management application built with FastAPI, SQLAlchemy, Postgresql, and a plain HTML/CSS/JavaScript frontend.

Users can register, sign in, create projects, and manage tasks on a Kanban-style board.

## Features

- User registration and login
- JWT-based authentication
- Password hashing with bcrypt
- Create, view, edit, and delete projects
- Create, view, edit, and delete tasks
- Task statuses: To Do, In Progress, and Done
- Optional task due dates
- Postgresql database storage
- Interactive FastAPI API documentation
- Locust load-testing configuration

## Tech Stack

- Python 3.12+
- FastAPI
- Uvicorn
- SQLAlchemy
- Postgresql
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
|-- scripts/
|   `-- migrate_sqlite_to_postgres.py
`-- testing/
    `-- locustfile.py
```

## Prerequisites

Choose one setup method:

- Python 3.12 or newer
- Docker Desktop with Docker Compose

## Run Locally on Windows

The recommended setup runs both the app and PostgreSQL in Docker Compose. Follow the [SQLite-to-PostgreSQL migration](#migrate-existing-sqlite-data) steps first if you want to keep existing records, then open http://localhost:8000.

To run Uvicorn directly from a Python virtual environment, start the Compose database first, activate your environment, install `project_management/requirements.txt`, and set the PostgreSQL URL:

```powershell
docker compose up -d db

py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r project_management\requirements.txt

$env:POSTGRES_PASSWORD = (Get-Content .env | Where-Object { $_ -like "POSTGRES_PASSWORD=*" }) -replace "^POSTGRES_PASSWORD=", ""
$env:DATABASE_URL = "postgresql+psycopg2://project_manager:$($env:POSTGRES_PASSWORD)@127.0.0.1:5433/project_manager"
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The direct Python setup expects the migration to have been run if SQLite records need to be retained. Stop Uvicorn with `Ctrl+C`.

## Run with Docker

Create a root `.env` file containing a generated password:

```powershell
$password = python -c "import secrets; print(secrets.token_hex(32))"
Set-Content -Encoding ASCII .env "POSTGRES_PASSWORD=$password"
```

The root `.gitignore` excludes `.env`. Start PostgreSQL and import existing SQLite data with:

```powershell
docker compose run --rm migrate
```

Then build and start the app:

```powershell
docker compose up --build -d web
docker compose ps
docker compose logs -f web
```

Open http://localhost:8000. PostgreSQL is available to local development tools at `127.0.0.1:5433`; the web container connects to the database service at `db:5432`.

Stop containers without deleting the database volume:

```powershell
docker compose down
```

> Do not use `docker compose down -v` unless you intend to delete the PostgreSQL database.

## Migrate Existing SQLite Data

The migration command copies users, projects, and tasks from root `app.db`, preserving their IDs and password hashes. It refuses to write into non-empty PostgreSQL tables and leaves `app.db` unchanged. The source database should not be receiving writes while the migration runs.

```powershell
docker compose run --rm migrate
```

Expected output includes the number of records copied from each table. The migration runs inside a transaction, and the PostgreSQL ID sequences are reset to continue after the imported IDs.

If PostgreSQL already contains records, the migration stops rather than overwrite or duplicate them. Back up `app.db` before migrating. After confirming the PostgreSQL copy works, retain the SQLite file as a backup until you no longer need it.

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

The application uses SQLAlchemy with PostgreSQL. Set `DATABASE_URL` to a PostgreSQL connection string; SQLite URLs are no longer accepted by the application:

```text
postgresql+psycopg2://project_manager:<password>@db:5432/project_manager
```

In Docker Compose, the PostgreSQL database is persisted in the named `postgres_data` volume. Tables are created automatically when [main.py](main.py) starts. The SQLite database is only used as the source for the one-time migration script.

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

> Load tests create records in PostgreSQL. Use a separate database or disposable environment if needed.

## Configuration Notes

- The frontend API URL is hardcoded to `http://localhost:8000`.
- CORS allows all origins, methods, and headers.
- The JWT secret and token-expiry settings are currently stored in [project_management/auth.py](project_management/auth.py).
- Access tokens expire after 30 minutes.
- The database URL is supplied through the `DATABASE_URL` environment variable.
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
