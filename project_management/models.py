import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship, declarative_base
from datetime import datetime

Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id: Mapped[int]= mapped_column(primary_key = True)
    name: Mapped[str] = mapped_column(sa.String(50), nullable=False)
    email:Mapped[str] = mapped_column(sa.String(50),unique=True,nullable=False)
    projects = relationship("Project", back_populates="owner")
    hashed_password:Mapped[str]=mapped_column(sa.String(255),nullable= False)
    created_at: Mapped[sa.DateTime]=mapped_column(sa.DateTime,server_default = sa.func.now())
    
class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(sa.Integer, primary_key=True)
    title: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    description: Mapped[str] = mapped_column(sa.Text, nullable=True)
    owner_id: Mapped[int] = mapped_column(
        sa.Integer, sa.ForeignKey("users.id"), nullable=False, index=True
    )
    owner = relationship("User", back_populates="projects")
    created_at: Mapped[datetime] = mapped_column(sa.DateTime, server_default=sa.func.now())
    tasks = relationship("Task", back_populates="project", cascade="all, delete-orphan")

class Task(Base):
    __tablename__= "tasks"
    id:Mapped[int] = mapped_column(sa.Integer, primary_key=True)
    title:Mapped[str]=mapped_column(sa.String(100),nullable=False)
    description:Mapped[str]=mapped_column(sa.String(100),nullable= True)
    status:Mapped[str]=mapped_column(sa.String(20),nullable=False,default="ToDo")
    due_date:Mapped[datetime]=mapped_column(sa.DateTime, nullable=True)
    project_id:Mapped[int]=mapped_column(
        sa.Integer, sa.ForeignKey("projects.id"), nullable=False, index=True
    )
    created_at:Mapped[datetime]=mapped_column(sa.DateTime,server_default=sa.func.now())
    project = relationship("Project", back_populates="tasks")