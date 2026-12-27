# Project Manager
Live on : https://project-manager-693x.onrender.com 

A full-stack project and task management application built with FastAPI, SQLAlchemy, PostgreSQL, and a plain HTML/CSS/JavaScript frontend.

Users can register, sign in, create projects, and manage tasks on a Kanban-style board.

## Features

- User registration and login
- JWT authentication with embedded user IDs
- bcrypt password hashing
- Project and task CRUD operations
- Task statuses: `ToDo`, `InProgress`, and `Done`
- Optional task due dates
- PostgreSQL persistence
- PgBouncer transaction pooling
- Multi-worker Uvicorn deployment
- FastAPI interactive API documentation
- Locust step-load benchmarking with SLA checks and HTML reports

## Tech Stack

- Python 3.13
- FastAPI
- Uvicorn
- SQLAlchemy 2
- PostgreSQL 16
- PgBouncer
- psycopg2
- Pydantic
- python-jose
- Passlib and bcrypt
- HTML, CSS, and JavaScript
- Docker and Docker Compose
- Locust

## Architecture

```text
Browser
   |
   v
Web container (FastAPI + 8 Uvicorn workers)
   |
   v
PgBouncer (transaction pool)
   |
   v
PostgreSQL 16
```

The web container connects to PgBouncer at `pgbouncer:5432`. PgBouncer connects to PostgreSQL at `db:5432`.

## Project Structure

```text
project_manager/
|-- main.py
|-- compose.yml
|-- Dockerfile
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
|   |   `-- users.py
|   `-- static/
|       `-- styles.css
|-- scripts/
|   `-- migrate_sqlite_to_postgres.py
|-- testing/
|   |-- locustfile.py
|   `-- token_gen.py
`-- reports/
```

## Prerequisites

- Docker Desktop with Docker Compose
- Python 3.12 or newer for the Locust benchmark
- A root `.env` file containing `POSTGRES_PASSWORD`

## Run with Docker

Create a root `.env` file:

```powershell
$password = python -c "import secrets; print(secrets.token_hex(32))"
Set-Content -Encoding ASCII .env "POSTGRES_PASSWORD=$password"
```

Build and start PostgreSQL, PgBouncer, and the web application:

```powershell
docker compose up --build -d web
docker compose ps
```

Open:

```text
http://localhost:8000
```

Check the web endpoint:

```powershell
curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:8000/
```

The result should be:

```text
200
```

Stop the stack without deleting the database:

```powershell
docker compose down
```

> Do not use `docker compose down -v` unless you want to delete the PostgreSQL data volume.

## Run Locally Without Docker for the Web App

Start only PostgreSQL:

```powershell
docker compose up -d db
```

Create and activate a virtual environment:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r project_management\requirements.txt
```

Set the host database URL:

```powershell
$password = (Get-Content .env | Where-Object { $_ -like "POSTGRES_PASSWORD=*" }) -replace "^POSTGRES_PASSWORD=", ""
$env:DATABASE_URL = "postgresql+psycopg2://project_manager:$password@127.0.0.1:5433/project_manager"
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The host database port is `5433`. The web container uses `db:5432` through PgBouncer.

## Database

The application accepts only PostgreSQL URLs:

```text
postgresql+psycopg2://project_manager:<password>@pgbouncer:5432/project_manager
```

Docker Compose provides:

- PostgreSQL 16 with `max_connections=300`
- PgBouncer transaction pooling
- A maximum of 120 PostgreSQL server connections
- SQLAlchemy pools in each Uvicorn worker

The database schema is created safely across multiple workers using a transaction-level PostgreSQL advisory lock in [main.py](main.py).

The main entities are:

- `User`
- `Project`
- `Task`

Projects are indexed by `owner_id`. Tasks are indexed by `project_id`.

## API Overview

All project and task routes require a JWT Bearer token.

### Authentication

| Method | Endpoint | Description |
|---|---|---|
| POST | `/signup` | Register a user |
| POST | `/login` | Obtain a JWT access token |
| DELETE | `/logout` | Return a cleared-token response |
| GET | `/me` | Return the authenticated user |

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

### Tasks

| Method | Endpoint | Description |
|---|---|---|
| POST | `/projects/{project_id}/tasks` | Create a task |
| GET | `/projects/{project_id}/tasks` | List tasks in a project |
| GET | `/projects/{project_id}/tasks/{task_id}` | Get a task |
| PUT | `/projects/{project_id}/tasks/{task_id}` | Update a task |
| DELETE | `/projects/{project_id}/tasks/{task_id}` | Delete a task |

Supported task statuses are `ToDo`, `InProgress`, and `Done`.

## Testing

Run the unit and query-count regression suite:

```powershell
python -m pytest testing\locustfile.py -v
```

The tests verify:

- JWT `uid` authentication
- Legacy token fallback
- CRUD responses
- SQL statement counts

## Load Benchmarking

[testing/locustfile.py](testing/locustfile.py) contains the Locust workload, SLA enforcement, and report generator.

The benchmark uses pre-generated JWT tokens instead of calling `/signup` and `/login` during the measured workload.

### Generate Tokens

Generate 400 fresh test users and JWT tokens:

```powershell
docker compose exec -T web python -m testing.token_gen |
  Set-Content -Encoding ascii testing\tokens.txt
```

Verify the token count:

```powershell
(Get-Content testing\tokens.txt).Count
```

Expected result:

```text
400
```

Tokens expire after 30 minutes. Generate them immediately before the benchmark.

### Run the Benchmark

Start the stack:

```powershell
docker compose up --build -d web
```

Run 100, 200, and 400 concurrent users:

```powershell
python testing\locustfile.py --steps 100,200,400 --duration 3m --stop-on-fail
```

Useful options:

- `--spawn-rate`: users added per second; default `20`
- `--duration`: duration per load step; default `3m`
- `--wait-min` / `--wait-max`: think time in seconds
- `--max-fail-ratio`: failure threshold; default `0.01`
- `--max-p95-ms`: p95 SLA threshold; default `500`
- `--stop-on-fail`: stop at the first failing step

The report is written to:

```text
reports\performance_report_<timestamp>.html
```

> Load tests create records in PostgreSQL. Use a disposable test database or reset the test database before benchmarking.

## Latest Performance Result

Measured against the current Docker Compose stack:

- 8 Uvicorn workers
- PostgreSQL 16
- PgBouncer transaction pooling
- 100, 200, and 400 concurrent users
- Zero think time
- 3 minutes per step
- 500 ms p95 SLA

| Concurrent Users | Requests | Failures | RPS | p50 | p95 | p99 | SLA |
|---:|---:|---:|---:|---:|---:|---:|:---:|
| 100 | 176,160 | 0 | 1,008.14 | 96 ms | 160 ms | 190 ms | PASS |
| 200 | 189,023 | 0 | **1,112.31** | 170 ms | 240 ms | 280 ms | PASS |
| 400 | 167,642 | 0 | 1,048.91 | 370 ms | 500 ms | 590 ms | PASS |

- **Total requests:** 532,825
- **Failures:** 0
- **Peak throughput:** 1,112.31 RPS at 200 concurrent users
- **400-user result:** passes the 500 ms p95 SLA
- **PostgreSQL CPU:** approximately 99% during the 400-user step
- **Web CPU:** approximately 741%
- **PgBouncer CPU:** approximately 50%

The individual PostgreSQL query plans remain fast:

```text
User email query:     0.163 ms
Project owner query:  0.082 ms
Task project query:   0.243 ms
```

The current limit is therefore PostgreSQL CPU saturation at 400 users, not slow indexes or missing database indexes.

## Configuration Notes

- The frontend API URL is hardcoded to `http://localhost:8000`.
- CORS allows all origins, methods, and headers.
- GZip compression applies to responses of 1,000 bytes or larger.
- Access tokens expire after 30 minutes and contain `"uid"`.
- Docker Compose sets `WEB_CONCURRENCY=8`.
- SQLAlchemy uses `DB_POOL_SIZE=25`, `DB_MAX_OVERFLOW=5`, and `DB_POOL_TIMEOUT=180`.
- PgBouncer uses transaction pooling with a default pool size of 100 and a maximum of 120 PostgreSQL server connections.
- PostgreSQL allows 300 connections.
- The Dockerfile defaults to 4 Uvicorn workers when `WEB_CONCURRENCY` is not set.

## Troubleshooting

### Docker daemon is unavailable

Start Docker Desktop and wait until Docker Engine is running:

```powershell
docker compose up --build
```

### Web endpoint closes the connection

Check the web container:

```powershell
docker compose ps
docker compose logs --tail 100 web
```

If startup workers are waiting on the database advisory lock, rebuild and restart the web service:

```powershell
docker compose up --build -d web
```

### `ModuleNotFoundError: No module named 'project_management'`

Run the token generator as a module:

```powershell
docker compose exec -T web python -m testing.token_gen
```

Do not run it as:

```powershell
python testing\token_gen.py
```

### Port 8000 is already in use

Stop the process using port 8000, or run Uvicorn on another port:

```powershell
python -m uvicorn main:app --reload --port 8001
```
