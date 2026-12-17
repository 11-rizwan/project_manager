import os
import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg2://test:test@localhost:5432/test")

from project_management import auth  # noqa: E402
from project_management.models import Base  # noqa: E402
from project_management.routes import users as routes  # noqa: E402
from project_management.schemas import (  # noqa: E402
    LoginRequest,
    ProjectCreate,
    ProjectOut,
    TaskCreate,
    TaskOut,
    UserCreate,
    UserOut,
)


@pytest.fixture()
def db_setup():
    engine = sa.create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionTesting = sessionmaker(
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        bind=engine,
    )

    executed_sql: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _track_sql(conn, cursor, statement, parameters, context, executemany):
        executed_sql.append(statement)

    db = SessionTesting()
    try:
        yield db, SessionTesting, executed_sql
    finally:
        db.close()
        engine.dispose()


def test_jwt_uid_avoids_db_lookup_and_supports_legacy_tokens(db_setup, monkeypatch):
    db, SessionTesting, executed_sql = db_setup
    monkeypatch.setattr(auth, "SessionLocal", SessionTesting)

    created = routes.create_user(
        UserCreate(name="Alice", email="alice@example.com", password="Secret123!"),
        db=db,
    )
    UserOut.model_validate(created)

    token_resp = routes.Login_User(
        LoginRequest(email="alice@example.com", password="Secret123!"),
        db=db,
    )
    token = token_resp["access_token"]

    executed_sql.clear()
    uid = auth.get_current_user_id(token)
    assert uid == created.id
    assert executed_sql == []

    # Legacy token without 'uid' claim falls back to DB lookup
    legacy_token = auth.create_access_token({"sub": "alice@example.com"})
    executed_sql.clear()
    fallback_uid = auth.get_current_user_id(legacy_token)
    assert fallback_uid == created.id
    assert len(executed_sql) == 1


def test_project_and_task_crud_and_query_counts(db_setup):
    db, _, executed_sql = db_setup

    user = routes.create_user(
        UserCreate(name="Bob", email="bob@example.com", password="Secret123!"),
        db=db,
    )
    other = routes.create_user(
        UserCreate(name="Eve", email="eve@example.com", password="Secret123!"),
        db=db,
    )

    # Create project without extra refresh SELECT
    executed_sql.clear()
    project = routes.create_project(
        ProjectCreate(title="Perf Project", description="Desc"),
        db=db,
        current_user_id=user.id,
    )
    ProjectOut.model_validate(project)
    assert project.id is not None
    assert project.created_at is not None
    assert len(executed_sql) == 1

    # Update project without extra refresh SELECT
    executed_sql.clear()
    updated_project = routes.update_project(
        project.id,
        ProjectCreate(title="Perf Project v2", description="Updated"),
        db=db,
        current_user_id=user.id,
    )
    assert updated_project.title == "Perf Project v2"
    assert updated_project.created_at == project.created_at
    assert len(executed_sql) == 2  # 1 SELECT + 1 UPDATE

    # Create tasks
    t1 = routes.create_task(
        project.id,
        TaskCreate(title="Task 1", description="A", status="ToDo"),
        db=db,
        current_user_id=user.id,
    )
    t2 = routes.create_task(
        project.id,
        TaskCreate(title="Task 2", description="B", status="InProgress"),
        db=db,
        current_user_id=user.id,
    )
    TaskOut.model_validate(t1)
    assert t1.created_at is not None

    # Single JOIN query for get_task
    executed_sql.clear()
    fetched = routes.get_task(project.id, t1.id, db=db, current_user_id=user.id)
    assert fetched.id == t1.id
    assert len(executed_sql) == 1

    # Single JOIN + UPDATE for update_task
    executed_sql.clear()
    updated_task = routes.update_task(
        project.id,
        t1.id,
        TaskCreate(title="Task 1 Done", description="A", status="Done"),
        db=db,
        current_user_id=user.id,
    )
    assert updated_task.status == "Done"
    assert len(executed_sql) == 2

    # Ownership check blocks other user
    with pytest.raises(HTTPException) as exc:
        routes.get_task(project.id, t1.id, db=db, current_user_id=other.id)
    assert exc.value.status_code == 404

    # Delete single task
    res = routes.delete_task(project.id, t1.id, db=db, current_user_id=user.id)
    assert res == {"detail": "Task deleted"}

    # Bulk delete project + remaining tasks in O(1) SQL statements (no Task SELECT)
    executed_sql.clear()
    del_res = routes.delete_project(project.id, db=db, current_user_id=user.id)
    assert del_res == {"detail": "Project deleted"}
    assert len(executed_sql) == 3  # 1 ownership SELECT + 1 bulk Task DELETE + 1 Project DELETE
    assert not any(
        sql.lstrip().upper().startswith("SELECT") and "FROM tasks" in sql
        for sql in executed_sql
    )
    assert t2.id is not None
