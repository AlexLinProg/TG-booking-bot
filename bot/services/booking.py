from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.catalog import GRID_MIN, Catalog, Master, Service
from bot.db import ACTIVE, Booking, SlotLock, Status
from bot.services import slots as sl
from bot.timeutil import from_db, to_db, utcnow


class BookingError(Exception):
    pass


class SlotTaken(BookingError):
    pass


class NotFound(BookingError):
    pass


@dataclass
class DayInfo:
    day: date
    state: str  # off / full / free


def lock_starts(start: datetime, end: datetime) -> list[datetime]:
    step = timedelta(minutes=GRID_MIN)
    out, t = [], start
    while t < end:
        out.append(t)
        t += step
    return out


class BookingService:
    def __init__(self, sessionmaker: async_sessionmaker, catalog: Catalog, tz: ZoneInfo):
        self.sm = sessionmaker
        self.catalog = catalog
        self.tz = tz

    @property
    def step(self) -> int:
        return self.catalog.rules.slot_step

    def now(self) -> datetime:
        return from_db(utcnow(), self.tz)

    def day_range(self, day: date) -> tuple[datetime, datetime]:
        start = datetime.combine(day, datetime.min.time(), tzinfo=self.tz)
        return start, start + timedelta(days=1)

    async def _busy(self, session: AsyncSession, master_id: str, start: datetime, end: datetime) -> list[sl.Interval]:
        s, e = to_db(start), to_db(end)
        q = select(Booking.start_at, Booking.end_at).where(
            Booking.master_id == master_id, Booking.status.in_(ACTIVE), Booking.start_at < e, Booking.end_at > s)
        return [(from_db(b0, self.tz), from_db(b1, self.tz)) for b0, b1 in (await session.execute(q)).all()]

    async def day_slots(self, service: Service, master: Master, day: date) -> list[sl.Slot]:
        async with self.sm() as session:
            busy = await self._busy(session, master.id, *self.day_range(day))
        return sl.master_day_slots(master, day, service.duration, self.step, busy, self.tz, self.now())

    async def days_overview(self, service: Service, master: Master) -> list[DayInfo]:
        days = sl.booking_days(self.now().date(), self.catalog.rules.days_ahead)
        async with self.sm() as session:
            busy = await self._busy(session, master.id, self.day_range(days[0])[0], self.day_range(days[-1])[1])
        now, out = self.now(), []
        for day in days:
            if not master.hours(day.weekday()):
                out.append(DayInfo(day, "off"))
                continue
            slots = sl.master_day_slots(master, day, service.duration, self.step, busy, self.tz, now)
            out.append(DayInfo(day, "free" if any(s.free for s in slots) else "full"))
        return out

    def _fits_schedule(self, master: Master, service: Service, start: datetime) -> bool:
        day_slots = sl.master_day_slots(master, start.date(), service.duration, self.step, [], self.tz, self.now())
        return any(s.start == start for s in day_slots)

    async def _lock(self, session: AsyncSession, booking: Booking) -> None:
        for t in lock_starts(booking.start_at, booking.end_at):
            session.add(SlotLock(master_id=booking.master_id, slot_start=t, booking_id=booking.id))
        try:
            await session.flush()
        except IntegrityError:
            raise SlotTaken("время уже занято")

    async def book(self, *, user_id: int, username: str | None, service: Service, master: Master,
                   start: datetime, client_name: str, phone: str, comment: str | None = None) -> Booking:
        start = start.astimezone(self.tz)
        end = start + timedelta(minutes=service.duration)
        async with self.sm() as session, session.begin():
            if not self._fits_schedule(master, service, start):
                raise SlotTaken("это время вне графика")
            if await self._busy(session, master.id, start, end):
                raise SlotTaken("время уже занято")
            booking = Booking(user_id=user_id, username=username, service_id=service.id, master_id=master.id,
                              start_at=to_db(start), end_at=to_db(end), price=service.price,
                              status=Status.PENDING, client_name=client_name, phone=phone, comment=comment)
            session.add(booking)
            await session.flush()
            await self._lock(session, booking)
        return booking

    async def _unlock(self, session: AsyncSession, booking_id: int) -> None:
        await session.execute(delete(SlotLock).where(SlotLock.booking_id == booking_id))

    async def decide(self, booking_id: int, admin_id: int, admin_name: str, confirm: bool) -> Booking:
        async with self.sm() as session, session.begin():
            booking = await session.get(Booking, booking_id)
            if not booking:
                raise NotFound("запись не найдена")
            booking.status = Status.CONFIRMED if confirm else Status.REJECTED
            booking.decided_by, booking.decided_by_name = admin_id, admin_name
            if not confirm:
                await self._unlock(session, booking.id)
        return booking

    async def get(self, booking_id: int) -> Booking | None:
        async with self.sm() as session:
            return await session.get(Booking, booking_id)
