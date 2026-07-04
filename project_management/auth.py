from passlib.context import CryptContext
from jose import jwt ,JWTError
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from fastapi import Depends,HTTPException
from fastapi.security import OAuth2PasswordBearer
from project_management.database import get_db
from project_management.models import User
pwd_context = CryptContext(schemes=["bcrypt"],deprecated="auto")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def get_current_user(token:str=Depends(oauth2_scheme),db:Session = Depends(get_db)):
    Credentials_exception = HTTPException(status_code=401,detail="Could not validate credentials",headers={"WWW-Authenticate":"Bearer"})
    payload = decode_access_token(token)

    if payload is None:
        raise Credentials_exception
    email:str = payload.get("sub")
    user = db.query(User).filter(User.email==email).first()
    if user is None:
        raise Credentials_exception
    return user

def hash_password(password:str):
    return pwd_context.hash(password)

def verify_password(plain_password:str,hashed_password:str):
    return pwd_context.verify(plain_password,hashed_password)

#JWT token constraints

SECRET_KEY = "1ba3cc3020994132f8d1a9ed6d7ed3670b4534513e644ad410a9245b6646e123"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRY_MINUTES = 30

#token creation

def create_access_token(data:dict):
    to_encode = data.copy()
    expiry =datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRY_MINUTES)
    to_encode.update({"exp":expiry})
    return jwt.encode(to_encode,SECRET_KEY,algorithm=ALGORITHM)

def decode_access_token(token:str):
    try:
        payload = jwt.decode(token,SECRET_KEY,algorithms=[ALGORITHM])
        return payload
    except JWTError:
        return None
