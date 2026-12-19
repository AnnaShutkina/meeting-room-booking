from sqlalchemy import String, Integer, Boolean, DateTime, ForeignKey, Text, func, Index
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import TSTZRANGE
from sqlalchemy import text
from src.db import Base
class User(Base):
    __tablename__="users"
    id:Mapped[int]=mapped_column(primary_key=True)
    username:Mapped[str]=mapped_column(String(80),unique=True)
    password_hash:Mapped[str]=mapped_column(String(255))
    role:Mapped[str]=mapped_column(String(20),default="employee")
class Resource(Base):
    __tablename__="resources"
    id:Mapped[int]=mapped_column(primary_key=True)
    name:Mapped[str]=mapped_column(String(120),unique=True)
    capacity:Mapped[int]=mapped_column(Integer)
    is_active:Mapped[bool]=mapped_column(Boolean,default=True)
    equipment:Mapped[str]=mapped_column(Text,default="")
    created_at:Mapped[object]=mapped_column(DateTime(timezone=True),server_default=func.now())
class Booking(Base):
    __tablename__="bookings"
    id:Mapped[int]=mapped_column(primary_key=True)
    resource_id:Mapped[int]=mapped_column(ForeignKey("resources.id"))
    user_id:Mapped[int]=mapped_column(ForeignKey("users.id"))
    starts_at:Mapped[object]=mapped_column(DateTime(timezone=True))
    ends_at:Mapped[object]=mapped_column(DateTime(timezone=True))
    status:Mapped[str]=mapped_column(String(20),default="pending")
    comment:Mapped[str|None]=mapped_column(Text,nullable=True)
    created_at:Mapped[object]=mapped_column(DateTime(timezone=True),server_default=func.now())
    calendar_data_stale:Mapped[bool]=mapped_column(Boolean,default=False)
    __table_args__=(Index("ix_bookings_resource_start","resource_id","starts_at"),Index("ix_bookings_user_status","user_id","status"))
class Idempotency(Base):
    __tablename__="idempotency_keys"
    id:Mapped[int]=mapped_column(primary_key=True)
    key:Mapped[str]=mapped_column(String(255),unique=True)
    body_hash:Mapped[str]=mapped_column(String(64))
    booking_id:Mapped[int|None]=mapped_column(ForeignKey("bookings.id"),nullable=True)
