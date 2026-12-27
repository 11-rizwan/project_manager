import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from project_management.database import engine
from project_management.models import Base
from project_management.routes import users

_DB_INIT_LOCK_ID = 84729103


def _init_db() -> None:
    """Create tables safely even when multiple Uvicorn workers boot concurrently."""
    if engine.dialect.name == "postgresql":
        with engine.connect() as conn:
            conn.execute(
                sa.text("SELECT pg_advisory_xact_lock(:lock_id)"),
                {"lock_id": _DB_INIT_LOCK_ID},
            )
            Base.metadata.create_all(bind=conn)
            conn.commit()
    else:
        Base.metadata.create_all(bind=engine)


app = FastAPI()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)

_init_db()
app.include_router(users.router)

app.mount("/static", StaticFiles(directory="project_management/static"), name="static")


@app.get("/")
def index():
    return FileResponse("project_management/frontend/index.html")


@app.get("/index.html")
def index_html():
    return FileResponse("project_management/frontend/index.html")


@app.get("/signup.html")
def signup():
    return FileResponse("project_management/frontend/signup.html")


@app.get("/dashboard.html")
def dashboard():
    return FileResponse("project_management/frontend/dashboard.html")


@app.get("/project.html")
def project():
    return FileResponse("project_management/frontend/project.html")
