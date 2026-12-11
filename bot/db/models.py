from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bot.timeutil import utcnow


class Base(DeclarativeBase):
    pass


class Status(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


ACTIVE = (Status.PENDING, Status.CONFIRMED)


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    direction_id: Mapped[str] = mapped_column(String(64))
    service_id: Mapped[str] = mapped_column(String(64))
    master_id: Mapped[str] = mapped_column(String(64), index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime)
    price: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=Status.PENDING, index=True)
    client_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # когда последний раз выбрали время (создание или перенос), по нему решаем, нужны ли напоминания
    booked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    moved_from: Mapped[datetime | None] = mapped_column(DateTime)
    decided_by: Mapped[int | None] = mapped_column(BigInteger)
    decided_by_name: Mapped[str | None] = mapped_column(String(100))
    reminded_day: Mapped[bool] = mapped_column(default=False)
    reminded_soon: Mapped[bool] = mapped_column(default=False)

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE


class SlotLock(Base):
    """Занятые 5-минутки мастера. Уникальность не даст двум записям пересечься даже при гонке."""
    __tablename__ = "slot_locks"
    __table_args__ = (UniqueConstraint("master_id", "slot_start", name="uq_master_slot"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    master_id: Mapped[str] = mapped_column(String(64))
    slot_start: Mapped[datetime] = mapped_column(DateTime)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), index=True)


class Closure(Base):
    """Время, которое админ закрыл у мастера."""
    __tablename__ = "closures"
    __table_args__ = (UniqueConstraint("master_id", "start_at", name="uq_master_closure"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    master_id: Mapped[str] = mapped_column(String(64), index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime)
    end_at: Mapped[datetime] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(BigInteger)


class AdminMessage(Base):
    """Какое сообщение о записи у какого админа лежит, чтобы обновить его у всех сразу."""
    __tablename__ = "admin_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(Integer)
