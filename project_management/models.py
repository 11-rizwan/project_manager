import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, declarative_base, relationship
from pydantic import BaseModel
from datetime import datetime

Base= declarative_base()
class project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(sa.Integer, primary_key=True)
    title: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    description: Mapped[str] = mapped_column(sa.Text, nullable=True)
    owner_id: Mapped[str] = mapped_column(sa.String(50), nullable=False)
    owner = relationship("User", back_populates="projects")
    created_at: Mapped[datetime] = mapped_column(sa.DateTime, server_default=sa.func.now())
