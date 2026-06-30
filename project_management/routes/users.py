from sqlalchemy.orm import Session
from fastapi import APIRouter ,HTTPException, Depends
from project_management.database import User,get_db
from project_management.auth import hash_password,verify_password,create_access_token,get_current_user
from project_management.schemas import UserCreate,UserOut,Token,LoginRequest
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