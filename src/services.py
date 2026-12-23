from datetime import datetime, timezone, timedelta
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from src.models import User,Resource,Booking,Idempotency
from src.errors import DomainError
from src.security import verify_password
import hashlib,json
ACTIVE=("pending","confirmed")
async def authenticate(db,username,password):
    u=await db.scalar(select(User).where(User.username==username))
    if not u or not verify_password(password,u.password_hash): return None
    return u
async def create_resource(db,data):
    r=Resource(name=data.name,capacity=data.capacity,is_active=data.is_active,equipment=",".join(data.equipment))
    db.add(r); await db.flush(); return r
async def create_booking(db,user,data,key,calendar):
    payload=data.model_dump(mode="json")
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    prior=await db.scalar(select(Idempotency).where(Idempotency.key==key))
    if prior:
        if prior.body_hash!=digest: raise DomainError(409,"IDEMPOTENCY_MISMATCH","Ключ уже использован с другим телом")
        return await db.get(Booking,prior.booking_id),False
    start=data.starts_at; end=data.ends_at
    if start.tzinfo is None or end.tzinfo is None: raise DomainError(422,"VALIDATION_ERROR","Нужен часовой пояс")
    duration=(end-start).total_seconds()/60
    now=datetime.now(timezone.utc)
    if start<=now or end<=start or duration<15 or duration>480 or start.minute%15 or start.second or start.microsecond:
        raise DomainError(422,"VALIDATION_ERROR","Некорректный временной интервал")
    resource=await db.get(Resource,data.resource_id)
    if not resource: raise DomainError(404,"NOT_FOUND","Переговорка не найдена")
    if not resource.is_active: raise DomainError(409,"RESOURCE_INACTIVE","Переговорка отключена")
    working,stale=await calendar.is_working(start.date())
    if not working: raise DomainError(422,"NON_WORKING_DAY","Дата не является рабочей")
    overlap=await db.scalar(select(Booking.id).where(Booking.resource_id==data.resource_id,Booking.status.in_(ACTIVE),Booking.starts_at<end,Booking.ends_at>start).limit(1))
    if overlap: raise DomainError(409,"SLOT_TAKEN","Время уже занято")
    count = await db.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.user_id == user.id,
            Booking.status.in_(ACTIVE),
        )
    )

    if count >= 5:
        raise DomainError(
            409,
            "BOOKING_LIMIT_REACHED",
            "Достигнут лимит активных броней",
        )
    booking=Booking(resource_id=data.resource_id,user_id=user.id,starts_at=start,ends_at=end,status="pending",comment=data.comment,calendar_data_stale=stale)
    db.add(booking); await db.flush()
    db.add(Idempotency(key=key,body_hash=digest,booking_id=booking.id))
    await db.flush()
    return booking,True
