from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from project_management.database import SessionLocal, get_db
from project_management.models import User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

_CREDENTIALS_EXCEPTION = HTTPException(
    status_code=401,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def _decode_or_401(token: str) -> dict:
    payload = decode_access_token(token)
    if payload is None:
        raise _CREDENTIALS_EXCEPTION
    return payload


def get_current_user_id(token: str = Depends(oauth2_scheme)) -> int:
    """Extract user ID from JWT claims without hitting PostgreSQL when 'uid' is present."""
    payload = _decode_or_401(token)
    uid = payload.get("uid")
    if isinstance(uid, int) and not isinstance(uid, bool):
        return uid

    # Fallback for tokens issued without a 'uid' claim.
    email = payload.get("sub")
    if not email:
        raise _CREDENTIALS_EXCEPTION
    with SessionLocal() as db:
        user_id = db.query(User.id).filter(User.email == email).scalar()
    if user_id is None:
        raise _CREDENTIALS_EXCEPTION
    return user_id


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    payload = _decode_or_401(token)
    uid = payload.get("uid")
    if isinstance(uid, int) and not isinstance(uid, bool):
        user = db.query(User).filter(User.id == uid).first()
    else:
        email = payload.get("sub")
        if not email:
            raise _CREDENTIALS_EXCEPTION
        user = db.query(User).filter(User.email == email).first()

    if user is None:
        raise _CREDENTIALS_EXCEPTION
    return user


def hash_password(password: str):
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str):
    return pwd_context.verify(plain_password, hashed_password)


# JWT token constraints
SECRET_KEY = "1ba3cc3020994132f8d1a9ed6d7ed3670b4534513e644ad410a9245b6646e123"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRY_MINUTES = 30


# Token creation
def create_access_token(data: dict):
    to_encode = data.copy()
    expiry = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRY_MINUTES)
    to_encode.update({"exp": expiry})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str):
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None
