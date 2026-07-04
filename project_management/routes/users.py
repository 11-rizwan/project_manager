from sqlalchemy.orm import Session
from fastapi import APIRouter ,HTTPException, Depends
from project_management.database import get_db
from project_management.models import User,Project, Task
from project_management.auth import hash_password,verify_password,create_access_token,get_current_user
from project_management.schemas import UserCreate,UserOut,Token,LoginRequest,ProjectCreate,ProjectOut
router = APIRouter()

@router.post("/signup",response_model=UserOut)
def create_user(user:UserCreate,db:Session=Depends(get_db)):

    existing_user = db.query(User).filter(User.email==user.email).first()
    if existing_user:
        raise HTTPException(status_code=400,detail="Email already exists")
    hashedpassword= hash_password(user.password)
    new_user= User(name=user.name,email=user.email,hashed_password=hashedpassword)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user

@router.post("/login",response_model=Token)
def Login_User(user:LoginRequest,db:Session=Depends(get_db)):
    existing_user = db.query(User).filter(User.email==user.email).first()
    if not existing_user:
        raise HTTPException(status_code=401,detail="Invalid email or password")
    if not verify_password(user.password,existing_user.hashed_password):
        raise HTTPException(status_code=401,detail="Invalid email or password")
    access_token= create_access_token(data={"sub":existing_user.email})
    return {"access_token":access_token,"token_type":"Bearer"}

@router.get("/me",response_model=UserOut)
def read_current_user(current_user:User = Depends(get_current_user)):
    return current_user
@router.post("/projects",response_model=ProjectOut)
def create_project(project:ProjectCreate,db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    new_project= Project(title=project.title,description=project.description,owner_id=current_user.id)
    db.add(new_project)
    db.commit()
    db.refresh(new_project)
    return new_project
@router.get("/projects",response_model=list[ProjectOut])
def get_projects(db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    projects = db.query(Project).filter(Project.owner_id==current_user.id).all()
    return projects
@router.put("/projects/{project_id}",response_model=ProjectOut)
def update_project(project_id:int,project:ProjectCreate,db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    db_project = db.query(Project).filter(Project.id==project_id,Project.owner_id==current_user.id).first()
    if not db_project:
        raise HTTPException(status_code=404,detail="Project not found")
    db_project.title = project.title
    db_project.description = project.description
    db.commit()
    db.refresh(db_project)
    return db_project
@router.get("/projects/{project_id}",response_model=ProjectOut)
def get_project(project_id:int,db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    db_project = db.query(Project).filter(Project.id==project_id,Project.owner_id==current_user.id).first()
    if not db_project:
        raise HTTPException(status_code=404,detail="Project not found")
    return db_project 
@router.delete("/projects/{project_id}")
def delete_project(project_id:int,db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    db_project = db.query(Project).filter(Project.id==project_id,Project.owner_id==current_user.id).first()
    if not db_project:
        raise HTTPException(status_code=404,detail="Project not found")
    db.delete(db_project)
    db.commit()
    return {"detail": "Project deleted"}