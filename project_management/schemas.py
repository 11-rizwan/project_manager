from pydantic import BaseModel, EmailStr
from datetime import datetime
class UserCreate(BaseModel):
    name:str
    email:EmailStr
    password:str
class LoginRequest(BaseModel):
    email:EmailStr
    password:str
class UserOut(BaseModel):
    id:int
    name:str
    created_at:datetime
    model_config={"from_attributes":True}
class Token(BaseModel):
    access_token:str
    token_type:str = "Bearer"
class ProjectCreate(BaseModel):
    title:str
    description:str | None = None
class ProjectOut(BaseModel):
    id:int
    title:str
    description:str | None = None
    owner_id:int
    created_at:datetime
    model_config={"from_attributes":True}