from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import insert, literal
from sqlalchemy.orm import Session

from project_management.auth import (
    create_access_token,
    get_current_user,
    get_current_user_id,
    hash_password,
    verify_password,
)
from project_management.database import get_db
from project_management.models import Project, Task, User
from project_management.schemas import (
    LoginRequest,
    ProjectCreate,
    ProjectOut,
    TaskCreate,
    TaskOut,
    Token,
    UserCreate,
    UserOut,
)

router = APIRouter()


def _get_owned_project(db: Session, project_id: int, owner_id: int) -> Project:
    project = (
        db.query(Project)
        .filter(Project.id == project_id, Project.owner_id == owner_id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _ensure_project_owned(db: Session, project_id: int, owner_id: int) -> None:
    exists = (
        db.query(Project.id)
        .filter(Project.id == project_id, Project.owner_id == owner_id)
        .first()
    )
    if not exists:
        raise HTTPException(status_code=404, detail="Project not found")


def _get_owned_task(db: Session, project_id: int, task_id: int, owner_id: int) -> Task:
    task = (
        db.query(Task)
        .join(Project, Task.project_id == Project.id)
        .filter(
            Task.id == task_id,
            Task.project_id == project_id,
            Project.owner_id == owner_id,
        )
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


# Sign up and Login Routes


@router.post("/signup", response_model=UserOut)
def create_user(user: UserCreate, db: Session = Depends(get_db)):
    existing_user_id = db.query(User.id).filter(User.email == user.email).first()
    if existing_user_id:
        raise HTTPException(status_code=400, detail="Email already exists")
    hashed_password = hash_password(user.password)
    new_user = User(name=user.name, email=user.email, hashed_password=hashed_password)
    db.add(new_user)
    db.commit()
    return new_user


@router.post("/login", response_model=Token)
def Login_User(user: LoginRequest, db: Session = Depends(get_db)):
    existing_user = (
        db.query(User.id, User.email, User.hashed_password)
        .filter(User.email == user.email)
        .first()
    )
    if not existing_user or not verify_password(user.password, existing_user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    access_token = create_access_token(
        data={"sub": existing_user.email, "uid": existing_user.id}
    )
    return {"access_token": access_token, "token_type": "Bearer"}


@router.delete("/logout", response_model=Token)
def logout_user():
    return {"access_token": None, "token_type": "Bearer"}


@router.get("/me", response_model=UserOut)
def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user


# Project Routes


@router.post("/projects", response_model=ProjectOut)
def create_project(
    project: ProjectCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    new_project = Project(
        title=project.title,
        description=project.description,
        owner_id=current_user_id,
    )
    db.add(new_project)
    db.commit()
    return new_project


@router.get("/projects", response_model=list[ProjectOut])
def get_projects(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return db.query(Project).filter(Project.owner_id == current_user_id).all()


@router.put("/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    project: ProjectCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    db_project = _get_owned_project(db, project_id, current_user_id)
    db_project.title = project.title
    db_project.description = project.description
    db.commit()
    return db_project


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return _get_owned_project(db, project_id, current_user_id)


@router.delete("/projects/{project_id}")
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    _ensure_project_owned(db, project_id, current_user_id)
    db.query(Task).filter(Task.project_id == project_id).delete(synchronize_session=False)
    db.query(Project).filter(
        Project.id == project_id, Project.owner_id == current_user_id
    ).delete(synchronize_session=False)
    db.commit()
    return {"detail": "Project deleted"}


# Task Routes


@router.post("/projects/{project_id}/tasks", response_model=TaskOut)
def create_task(
    project_id: int,
    task: TaskCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    insert_task = (
        insert(Task)
        .from_select(
            [
                Task.title,
                Task.description,
                Task.status,
                Task.due_date,
                Task.project_id,
            ],
            db.query(
                literal(task.title),
                literal(task.description),
                literal(task.status),
                literal(task.due_date),
                literal(project_id),
            ).filter(
                Project.id == project_id,
                Project.owner_id == current_user_id,
            ),
        )
        .returning(Task)
    )

    new_task = db.execute(insert_task).scalar_one_or_none()

    if new_task is None:
        raise HTTPException(status_code=404, detail="Project not found")

    db.commit()
    return new_task


@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def get_tasks(
    project_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    _ensure_project_owned(db, project_id, current_user_id)
    return db.query(Task).filter(Task.project_id == project_id).all()


@router.put("/projects/{project_id}/tasks/{task_id}", response_model=TaskOut)
def update_task(
    project_id: int,
    task_id: int,
    task: TaskCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    db_task = _get_owned_task(db, project_id, task_id, current_user_id)
    db_task.title = task.title
    db_task.description = task.description
    db_task.status = task.status
    db_task.due_date = task.due_date
    db.commit()
    return db_task


@router.get("/projects/{project_id}/tasks/{task_id}", response_model=TaskOut)
def get_task(
    project_id: int,
    task_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    return _get_owned_task(db, project_id, task_id, current_user_id)


@router.delete("/projects/{project_id}/tasks/{task_id}")
def delete_task(
    project_id: int,
    task_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    db_task = _get_owned_task(db, project_id, task_id, current_user_id)
    db.delete(db_task)
    db.commit()
    return {"detail": "Task deleted"}
