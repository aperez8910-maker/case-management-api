import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4, UUID
from typing import Literal
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import FastAPI, Depends, HTTPException, Request, Response, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field, ConfigDict
from sqlalchemy import create_engine, String, Text, DateTime, ForeignKey, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session
from sqlalchemy.exc import IntegrityError

DATABASE_URL = os.environ['DATABASE_URL']
SECRET = os.environ['JWT_SECRET']
if len(SECRET) < 32:
    raise RuntimeError('JWT_SECRET must contain at least 32 characters')
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
class Base(DeclarativeBase): pass

def now(): return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)

class Case(Base):
    __tablename__ = 'cases'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default='')
    notes: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(20), default='open')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
class Profile(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: EmailStr
class Token(BaseModel):
    access_token: str
    token_type: str = 'bearer'
Status = Literal['open','in_progress','closed']
class CaseInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str = Field(min_length=1,max_length=200)
    description: str = Field(default='',max_length=10000)
    notes: str = Field(default='',max_length=10000)
    status: Status = 'open'
class CasePatch(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str | None = Field(default=None,min_length=1,max_length=200)
    description: str | None = Field(default=None,max_length=10000)
    notes: str | None = Field(default=None,max_length=10000)
    status: Status | None = None
class CaseOutput(CaseInput):
    model_config = ConfigDict(from_attributes=True)
    id: str
    owner_id: str
    created_at: datetime
    updated_at: datetime

app = FastAPI(title='Case Management API',version='1.0.0')
ph = PasswordHasher()
dummy_hash = ph.hash('not-a-real-account-password')
bearer = HTTPBearer(auto_error=False)

def db():
    with Session(engine) as session: yield session

def unauthorized():
    return HTTPException(401,'Invalid or missing credentials',headers={'WWW-Authenticate':'Bearer'})

def current_user(token: HTTPAuthorizationCredentials | None = Depends(bearer), session: Session = Depends(db)):
    if token is None: raise unauthorized()
    try:
        claims = jwt.decode(token.credentials, SECRET, algorithms=['HS256'], issuer='case-management-api', audience='case-management-api', options={'require':['exp','sub','iat']})
        user = session.get(User, claims['sub'])
    except jwt.InvalidTokenError:
        raise unauthorized()
    if user is None: raise unauthorized()
    return user

@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=400,content={'detail':'Invalid request input'})

@app.get('/health')
def health(session: Session = Depends(db)):
    session.execute(text('SELECT 1'))
    return {'status':'ok'}

@app.post('/auth/register',status_code=201,response_model=Profile)
def register(data: Credentials, session: Session = Depends(db)):
    user = User(email=data.email.lower(),password_hash=ph.hash(data.password))
    session.add(user)
    try: session.commit()
    except IntegrityError:
        session.rollback(); raise HTTPException(400,'Account cannot be registered')
    session.refresh(user)
    return user

@app.post('/auth/login',response_model=Token)
def login(data: Credentials, session: Session = Depends(db)):
    user = session.scalar(select(User).where(User.email==data.email.lower()))
    try: ph.verify(user.password_hash if user else dummy_hash,data.password)
    except VerificationError: raise unauthorized()
    if user is None: raise unauthorized()
    issued = now()
    return Token(access_token=jwt.encode({'sub':user.id,'iat':issued,'exp':issued+timedelta(minutes=30),'iss':'case-management-api','aud':'case-management-api'},SECRET,algorithm='HS256'))

@app.get('/auth/profile',response_model=Profile)
def profile(user: User = Depends(current_user)): return user

def owned(id: str, user: User, session: Session):
    try: case_id = str(UUID(id))
    except ValueError: raise HTTPException(400,'Invalid case identifier')
    case = session.scalar(select(Case).where(Case.id==case_id,Case.owner_id==user.id))
    if case is None: raise HTTPException(404,'Case not found')
    return case

@app.post('/cases',status_code=201,response_model=CaseOutput)
def create_case(data: CaseInput, response: Response, user: User = Depends(current_user), session: Session = Depends(db)):
    case = Case(**data.model_dump(),owner_id=user.id)
    session.add(case); session.commit(); session.refresh(case)
    response.headers['Location'] = f'/cases/{case.id}'
    return case

@app.get('/cases',response_model=list[CaseOutput])
def list_cases(user: User = Depends(current_user), session: Session = Depends(db), limit: int = Query(50,ge=1,le=100), offset: int = Query(0,ge=0)):
    return session.scalars(select(Case).where(Case.owner_id==user.id).order_by(Case.created_at.desc(),Case.id).offset(offset).limit(limit)).all()

@app.get('/cases/{id}',response_model=CaseOutput)
def get_case(id: str,user: User = Depends(current_user),session: Session = Depends(db)): return owned(id,user,session)

@app.patch('/cases/{id}',response_model=CaseOutput)
def patch_case(id: str,data: CasePatch,user: User = Depends(current_user),session: Session = Depends(db)):
    case = owned(id,user,session)
    changes = data.model_dump(exclude_unset=True)
    if not changes or any(v is None for v in changes.values()): raise HTTPException(400,'Provide non-null changes')
    for key,value in changes.items(): setattr(case,key,value)
    session.commit(); session.refresh(case); return case

@app.delete('/cases/{id}',status_code=204)
def delete_case(id: str,user: User = Depends(current_user),session: Session = Depends(db)):
    case = owned(id,user,session); session.delete(case); session.commit(); return Response(status_code=204)
