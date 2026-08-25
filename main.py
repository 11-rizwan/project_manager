from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from project_management.routes import users
from project_management.models import Base
from project_management.database import engine
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(bind=engine)
app.include_router(users.router)

app.mount("/static", StaticFiles(directory="project_management/static"), name="static")

@app.get("/")
def index():
    return FileResponse("project_management/frontend/index.html")