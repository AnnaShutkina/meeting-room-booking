from contextlib import asynccontextmanager
from datetime import datetime,timezone
import asyncio
import httpx
import jwt
from fastapi import FastAPI,Depends,Header,Query
from fastapi.security import HTTPBearer,HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.db import Session
from src.config import settings
from src.models import User,Resource,Booking
from src.schemas import *
from src.security import make_token,decode_token
from src.errors import DomainError,domain_handler,validation_handler
from src.services import *
from src.calendar import WorkCalendar
from fastapi.exceptions import RequestValidationError
@asynccontextmanager
async def lifespan(app):
    app.state.http=httpx.AsyncClient(base_url=settings.calendar_base_url,timeout=httpx.Timeout(2.0,connect=1.0))
    app.state.calendar=WorkCalendar(app.state.http)
    async def expire():
        while True:
            async with Session() as db:
                async with db.begin():
                    await db.execute(Booking.__table__.update().where(Booking.status=="pending",Booking.starts_at<datetime.now(timezone.utc)).values(status="cancelled"))
            await asyncio.sleep(60)
    task=asyncio.create_task(expire())
    yield
    task.cancel()
    try: await task
    except asyncio.CancelledError: pass
    await app.state.http.aclose()
app=FastAPI(title="Meeting Room Booking API",version="1.0.0",lifespan=lifespan)
@app.middleware("http")
async def api_prefix(request, call_next):
    prefix=settings.api_prefix
    if prefix and request.scope["path"].startswith(prefix):
        request.scope["path"]=request.scope["path"][len(prefix):] or "/"
        request.scope["raw_path"]=request.scope["path"].encode()
    return await call_next(request)
app.add_exception_handler(DomainError,domain_handler)
app.add_exception_handler(RequestValidationError,validation_handler)
security=HTTPBearer(auto_error=False)
async def db_dep():
    async with Session() as db: yield db
async def current_user(credentials:HTTPAuthorizationCredentials|None=Depends(security),db:AsyncSession=Depends(db_dep)):
    uid=decode_token(credentials.credentials) if credentials else None
    user=await db.get(User,uid) if uid else None
    if not user: raise DomainError(401,"UNAUTHORIZED","Требуется авторизация")
    return user
@app.get("/health")
async def health(): return {"status":"ok"}
@app.post("/auth/token",response_model=TokenOut)
async def token(data:Credentials,db:AsyncSession=Depends(db_dep)):
    user=await authenticate(db,data.username,data.password)
    if not user: raise DomainError(401,"UNAUTHORIZED","Неверный логин или пароль")
    return TokenOut(access_token=make_token(user.id))
@app.post("/resources",response_model=ResourceOut,status_code=201)
async def add_resource(data:ResourceIn,user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    if user.role!="admin": raise DomainError(403,"FORBIDDEN","Недостаточно прав")
    r=await create_resource(db,data); await db.commit()
    return ResourceOut(id=r.id,name=r.name,capacity=r.capacity,is_active=r.is_active,equipment=r.equipment,created_at=r.created_at)
@app.get("/resources",response_model=list[ResourceOut])
async def resources(equipment:str|None=None,db:AsyncSession=Depends(db_dep),user:User=Depends(current_user)):
    rows=(await db.scalars(select(Resource))).all()
    return [ResourceOut(id=r.id,name=r.name,capacity=r.capacity,is_active=r.is_active,equipment=r.equipment,created_at=r.created_at) for r in rows if not equipment or equipment in r.equipment.split(",")]
@app.post("/bookings",response_model=BookingOut,status_code=201)
async def add_booking(data:BookingIn,idem_key:str=Header(alias="Idempotency-Key"),user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    try:
        booking,created=await create_booking(db,user,data,idem_key,app.state.calendar)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise DomainError(409,"SLOT_TAKEN","Время уже занято")
    return booking
@app.get("/bookings")
async def list_bookings(resource_id:int|None=None,status:str|None=None,limit:int=Query(20,ge=1),offset:int=Query(0,ge=0),sort:str="starts_at",user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    if sort not in {"starts_at","created_at","ends_at"}: raise DomainError(400,"BAD_REQUEST","Неизвестное поле сортировки")
    limit=min(limit,100)
    q=select(Booking).where(Booking.user_id==user.id)
    if resource_id is not None:q=q.where(Booking.resource_id==resource_id)
    if status:q=q.where(Booking.status==status)
    total=len((await db.scalars(q)).all())
    rows=(await db.scalars(q.order_by(getattr(Booking,sort)).limit(limit).offset(offset))).all()
    return {"data":[BookingOut.model_validate(x) for x in rows],"pagination":{"total":total,"limit":limit,"offset":offset,"has_more":offset+len(rows)<total}}
async def change_status(booking_id,user,db,status):
    booking=await db.get(Booking,booking_id)
    if not booking: raise DomainError(404,"NOT_FOUND","Бронь не найдена")
    if booking.user_id!=user.id: raise DomainError(403,"FORBIDDEN","Недостаточно прав")
    if booking.status not in ACTIVE: raise DomainError(409,"CONFLICT","Недопустимый переход статуса")
    booking.status=status
    return booking
@app.post("/bookings/{booking_id}/confirm",response_model=BookingOut)
async def confirm(booking_id:int,user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    b=await change_status(booking_id,user,db,"confirmed"); await db.commit()
    return b
@app.post("/bookings/{booking_id}/cancel",response_model=BookingOut)
async def cancel(booking_id:int,user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    b=await change_status(booking_id,user,db,"cancelled"); await db.commit()
    return b
@app.get("/resources/{resource_id}/availability")
async def availability(resource_id:int,date_:str=Query(alias="date"),user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    from datetime import date,time,timedelta
    day=date.fromisoformat(date_)
    busy=(await db.scalars(select(Booking).where(Booking.resource_id==resource_id,Booking.status.in_(ACTIVE),Booking.starts_at>=datetime.combine(day,time.min,tzinfo=timezone.utc),Booking.starts_at<datetime.combine(day+timedelta(days=1),time.min,tzinfo=timezone.utc)))).all()
    slots=[]
    for minute in range(9*60,18*60,15):
        start=datetime.combine(day,time(minute//60,minute%60),tzinfo=timezone.utc); end=start+timedelta(minutes=15)
        if not any(x.starts_at<end and x.ends_at>start for x in busy): slots.append({"starts_at":start.isoformat(),"ends_at":end.isoformat()})
    return {"slots":slots}
