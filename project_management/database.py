import sqlalchemy as sa

engine = sa.create_engine("sqlite:///app.db", echo=True)

SessionLocal = sa.orm.sessionmaker(autocommit=False, autoflush=False,bind=engine)


def get_db():
    db=SessionLocal()
    try:
        yield db
    finally:
        db.close()


