import sqlalchemy as sa
from sqlalchemy.orm import Mapped, declarative_base, mapped_column,relationship

engine = sa.create_engine("sqlite:///app.db", echo=True)

SessionLocal = sa.orm.sessionmaker(autocommit=False, autoflush=False,bind=engine)

Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id: Mapped[int]= mapped_column(primary_key = True)
    name: Mapped[str] = mapped_column(sa.String(50), nullable=False)
    email:Mapped[str] = mapped_column(sa.String(50),unique=True,nullable=False)
    projects = relationship("project", back_populates="owner")
    hashed_password:Mapped[str]=mapped_column(sa.String(255),nullable= False)
    created_at: Mapped[sa.DateTime]=mapped_column(sa.DateTime,server_default = sa.func.now())
    
def get_db():
    db=SessionLocal()
    try:
        yield db
    finally:
        db.close()


