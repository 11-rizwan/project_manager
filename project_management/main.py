from fastapi import FastAPI
from project_management.routes import users
from project_management.models import Base
from project_management.database import engine

app=FastAPI()
Base.metadata.create_all(bind=engine)
app.include_router(users.router)