from contextlib import asynccontextmanager
import asyncio
from datetime import datetime, date, time, timedelta, timezone

import httpx
from fastapi import (
    FastAPI,
    Depends,
    Header,
    Query,
    Response,
)
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.exceptions import RequestValidationError

from src.db import Session
from src.config import settings
from src.models import User, Resource, Booking
from src.schemas import *
from src.security import make_token, decode_token
from src.errors import DomainError, domain_handler, validation_handler
from src.services import (
    ACTIVE,
    authenticate,
    create_resource,
    create_booking,
)
from src.calendar import WorkCalendar
@asynccontextmanager
async def lifespan(app):
    app.state.http=httpx.AsyncClient(base_url=settings.calendar_base_url,timeout=httpx.Timeout(2.0,connect=1.0))
    app.state.calendar=WorkCalendar(app.state.http)
    async def expire():
        while True:
            try:
                async with Session() as db:
                    async with db.begin():
                        expiration_time = (
                            datetime.now(timezone.utc)
                            - timedelta(minutes=15)
                        )

                        await db.execute(
                            Booking.__table__.update()
                            .where(
                                Booking.status == "pending",
                                Booking.created_at <= expiration_time,
                            )
                            .values(status="cancelled")
                        )

            except asyncio.CancelledError:
                raise

            except Exception:
            # Ошибка одного цикла не должна останавливать задачу.
                pass

            await asyncio.sleep(30)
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
@app.post("/auth/token", response_model=TokenOut)
async def token(data:Credentials,db:AsyncSession=Depends(db_dep)):
    user=await authenticate(db,data.username,data.password)
    if not user: raise DomainError(401,"UNAUTHORIZED","Неверный логин или пароль")
    return TokenOut(access_token=make_token(user.id))
@app.post("/resources", response_model=ResourceOut, status_code=201)
async def add_resource(
    data: ResourceIn,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(db_dep),
):
    if user.role != "admin":
        raise DomainError(
            403,
            "FORBIDDEN",
            "Недостаточно прав",
        )

    resource = await create_resource(db, data)
    await db.commit()
    await db.refresh(resource)

    response.headers["Location"] = (
        f"{settings.api_prefix}/resources/{resource.id}"
    )

    return ResourceOut.model_validate(resource)
@app.get("/resources", response_model=ResourceList)
async def resources(
    limit: int = Query(20, ge=1),
    offset: int = Query(0, ge=0),
    is_active: bool | None = None,
    equipment: str | None = None,
    db: AsyncSession = Depends(db_dep),
    user: User = Depends(current_user),
):
    limit = min(limit, 100)

    conditions = []

    if is_active is not None:
        conditions.append(Resource.is_active == is_active)

    if equipment:
        conditions.append(
            func.position(
                f",{equipment},",
                func.concat(",", Resource.equipment, ","),
            ) > 0
        )

    query = select(Resource).where(*conditions)

    total = await db.scalar(
        select(func.count()).select_from(Resource).where(*conditions)
    )

    rows = (
        await db.scalars(
            query
            .order_by(Resource.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return {
        "data": [
            ResourceOut.model_validate(resource)
            for resource in rows
        ],
        "pagination": {
            "total": total or 0,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(rows) < (total or 0),
        },
    }
@app.get("/resources/{resource_id}", response_model=ResourceOut)
async def get_resource(
    resource_id: int,
    db: AsyncSession = Depends(db_dep),
    user: User = Depends(current_user),
):
    resource = await db.get(Resource, resource_id)

    if resource is None:
        raise DomainError(
            404,
            "NOT_FOUND",
            "Переговорка не найдена",
        )

    return ResourceOut.model_validate(resource)
@app.post("/bookings", response_model=BookingOut, status_code=201)
async def add_booking(
    data: BookingIn,
    response: Response,
    idem_key: str = Header(alias="Idempotency-Key"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(db_dep),
):
    try:
        booking, created = await create_booking(
            db, user, data, idem_key, app.state.calendar
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise DomainError(409, "SLOT_TAKEN", "Время уже занято")

    response.headers["Location"] = (
        f"{settings.api_prefix}/bookings/{booking.id}"
    )
    return booking
@app.get("/bookings")
async def list_bookings(
    resource_id: int | None = None,
    status: str | None = None,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(20, ge=1),
    offset: int = Query(0, ge=0),
    sort: str = "starts_at",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(db_dep),
):
    limit = min(limit, 100)

    sort_fields = {
        "starts_at": Booking.starts_at,
        "created_at": Booking.created_at,
    }

    descending = sort.startswith("-")
    sort_name = sort[1:] if descending else sort

    if sort_name not in sort_fields:
        raise DomainError(
            400,
            "INVALID_REQUEST",
            "Недопустимое значение параметра sort",
        )

    if from_ is not None and to is not None and from_ >= to:
        raise DomainError(
            400,
            "INVALID_REQUEST",
            "Параметр from должен быть меньше to",
        )

    conditions = [Booking.user_id == user.id]

    if resource_id is not None:
        conditions.append(Booking.resource_id == resource_id)

    if status is not None:
        conditions.append(Booking.status == status)

    if from_ is not None:
        conditions.append(Booking.starts_at >= from_)

    if to is not None:
        conditions.append(Booking.starts_at < to)

    query = select(Booking).where(*conditions)

    total = await db.scalar(
        select(func.count())
        .select_from(Booking)
        .where(*conditions)
    )

    order_column = sort_fields[sort_name]

    if descending:
        order_column = order_column.desc()
    else:
        order_column = order_column.asc()

    rows = (
        await db.scalars(
            query
            .order_by(order_column)
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return {
        "data": [
            BookingOut.model_validate(booking)
            for booking in rows
        ],
        "pagination": {
            "total": total or 0,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(rows) < (total or 0),
        },
    }
async def change_status(booking_id,user,db,status):
    booking=await db.get(Booking,booking_id)
    if not booking: raise DomainError(404,"NOT_FOUND","Бронь не найдена")
    if booking.user_id!=user.id: raise DomainError(403,"FORBIDDEN","Недостаточно прав")
    if booking.status != "pending":
        raise DomainError(
            409,
            "INVALID_STATE",
            "Недопустимый переход статуса",
        )
    booking.status=status
    return booking
@app.post("/bookings/{booking_id}/confirm", response_model=BookingOut)
@app.get("/bookings/{booking_id}", response_model=BookingOut)
async def get_booking(
    booking_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(db_dep),
):
    booking = await db.get(Booking, booking_id)

    if booking is None:
        raise DomainError(
            404,
            "NOT_FOUND",
            "Бронь не найдена",
        )

    if booking.user_id != user.id:
        raise DomainError(
            403,
            "FORBIDDEN",
            "Недостаточно прав",
        )

    return booking
async def confirm(booking_id:int,user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    b=await change_status(booking_id,user,db,"confirmed"); await db.commit()
    return b
@app.post("/bookings/{booking_id}/cancel", response_model=BookingOut)
async def cancel(booking_id:int,user:User=Depends(current_user),db:AsyncSession=Depends(db_dep)):
    b=await change_status(booking_id,user,db,"cancelled"); await db.commit()
    return b
@app.get("/resources/{resource_id}/availability")
async def availability(
    resource_id: int,
    date_: date = Query(alias="date"),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(db_dep),
):
    resource = await db.get(Resource, resource_id)

    if resource is None:
        raise DomainError(
            404,
            "NOT_FOUND",
            "Переговорка не найдена",
        )

    local_tz = timezone(timedelta(hours=3))

    day_start = datetime.combine(
        date_,
        time.min,
        tzinfo=local_tz,
    )

    day_end = day_start + timedelta(days=1)

    busy = (
        await db.scalars(
            select(Booking).where(
                Booking.resource_id == resource_id,
                Booking.status.in_(ACTIVE),
                Booking.starts_at < day_end,
                Booking.ends_at > day_start,
            )
        )
    ).all()

    slots = []

    for minute in range(9 * 60, 18 * 60, 15):
        start = datetime.combine(
            date_,
            time(minute // 60, minute % 60),
            tzinfo=local_tz,
        )

        end = start + timedelta(minutes=15)

        is_busy = any(
            booking.starts_at < end
            and booking.ends_at > start
            for booking in busy
        )

        if not is_busy:
            slots.append({
                "starts_at": start.isoformat(),
                "ends_at": end.isoformat(),
            })

    return {
        "resource_id": resource_id,
        "date": date_.isoformat(),
        "slots": slots,
    }
