from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.catalog import GRID_MIN, Catalog, Direction, Master, Service
from bot.db import ACTIVE, AdminMessage, Booking, Closure, SlotLock, Status
from bot.services import slots as sl
from bot.timeutil import from_db, to_db, utcnow


class BookingError(Exception):
    pass


class SlotTaken(BookingError):
    pass


class TooLate(BookingError):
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

    # --- занятость ---------------------------------------------------------------------

    async def _busy(self, session: AsyncSession, master_ids: list[str], start: datetime, end: datetime,
                    exclude_booking: int | None = None) -> dict[str, list[sl.Interval]]:
        s, e = to_db(start), to_db(end)
        busy: dict[str, list[sl.Interval]] = {m: [] for m in master_ids}
        q = select(Booking.master_id, Booking.start_at, Booking.end_at).where(
            Booking.master_id.in_(master_ids), Booking.status.in_(ACTIVE),
            Booking.start_at < e, Booking.end_at > s)
        if exclude_booking:
            q = q.where(Booking.id != exclude_booking)
        q2 = select(Closure.master_id, Closure.start_at, Closure.end_at).where(
            Closure.master_id.in_(master_ids), Closure.start_at < e, Closure.end_at > s)
        for query in (q, q2):
            for master_id, b0, b1 in (await session.execute(query)).all():
                busy[master_id].append((from_db(b0, self.tz), from_db(b1, self.tz)))
        return busy

    def _masters(self, direction: Direction, master_id: str | None) -> list[Master]:
        if master_id:
            m = direction.master(master_id)
            return [m] if m else []
        return list(direction.masters)

    async def day_slots(self, direction: Direction, service: Service, master_id: str | None, day: date,
                        exclude_booking: int | None = None) -> list[sl.Slot]:
        masters = self._masters(direction, master_id)
        async with self.sm() as session:
            busy = await self._busy(session, [m.id for m in masters], *self.day_range(day), exclude_booking)
        return sl.any_master_day_slots(masters, day, service.duration, self.step, busy, self.tz, self.now())

    async def days_overview(self, direction: Direction, service: Service, master_id: str | None,
                            exclude_booking: int | None = None) -> list[DayInfo]:
        masters = self._masters(direction, master_id)
        days = sl.booking_days(self.now().date(), self.catalog.rules.days_ahead)
        async with self.sm() as session:
            busy = await self._busy(session, [m.id for m in masters], self.day_range(days[0])[0],
                                    self.day_range(days[-1])[1], exclude_booking)
        now, out = self.now(), []
        for day in days:
            if not any(m.hours(day.weekday()) for m in masters):
                out.append(DayInfo(day, "off"))
                continue
            slots = sl.any_master_day_slots(masters, day, service.duration, self.step, busy, self.tz, now)
            out.append(DayInfo(day, "free" if any(s.free for s in slots) else "full"))
        return out

    # --- запись ------------------------------------------------------------------------

    async def _check_free(self, session: AsyncSession, master_id: str, start: datetime, end: datetime,
                          exclude_booking: int | None = None) -> None:
        busy = await self._busy(session, [master_id], start, end, exclude_booking)
        if busy[master_id]:
            raise SlotTaken("время уже занято")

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

    async def _unlock(self, session: AsyncSession, booking_id: int) -> None:
        await session.execute(delete(SlotLock).where(SlotLock.booking_id == booking_id))

    async def book(self, *, user_id: int, username: str | None, direction: Direction, service: Service,
                   master_id: str | None, start: datetime, client_name: str, phone: str,
                   comment: str | None = None, extra: dict | None = None) -> Booking:
        start = start.astimezone(self.tz)
        end = start + timedelta(minutes=service.duration)
        async with self.sm() as session, session.begin():
            masters = self._masters(direction, master_id)
            if master_id is None:
                busy = await self._busy(session, [m.id for m in masters], *self.day_range(start.date()))
                master = sl.pick_master(masters, start, service.duration, self.step, busy, self.tz)
                if master is None:
                    raise SlotTaken("все мастера заняты")
            else:
                if not masters:
                    raise NotFound("нет такого мастера")
                master = masters[0]
            if not self._fits_schedule(master, service, start):
                raise SlotTaken("это время вне графика")
            await self._check_free(session, master.id, start, end)

            booking = Booking(
                user_id=user_id, username=username, direction_id=direction.id, service_id=service.id,
                master_id=master.id, start_at=to_db(start), end_at=to_db(end), price=service.price,
                status=Status.CONFIRMED if direction.auto_confirm else Status.PENDING,
                client_name=client_name, phone=phone, comment=comment, extra=extra or {},
                booked_at=utcnow())
            session.add(booking)
            await session.flush()
            await self._lock(session, booking)
        return booking

    def can_change(self, booking: Booking) -> bool:
        limit = timedelta(hours=self.catalog.rules.change_hours)
        return booking.is_active and from_db(booking.start_at, self.tz) - self.now() >= limit

    async def _own_booking(self, session: AsyncSession, booking_id: int, user_id: int) -> Booking:
        booking = await session.get(Booking, booking_id)
        if not booking or booking.user_id != user_id:
            raise NotFound("запись не найдена")
        return booking

    async def cancel(self, booking_id: int, user_id: int) -> Booking:
        async with self.sm() as session, session.begin():
            booking = await self._own_booking(session, booking_id, user_id)
            if not self.can_change(booking):
                raise TooLate("отменить уже нельзя")
            booking.status = Status.CANCELLED
            await self._unlock(session, booking.id)
        return booking

    async def reschedule(self, booking_id: int, user_id: int, new_start: datetime) -> Booking:
        new_start = new_start.astimezone(self.tz)
        async with self.sm() as session, session.begin():
            booking = await self._own_booking(session, booking_id, user_id)
            if not self.can_change(booking):
                raise TooLate("перенести уже нельзя")
            direction = self.catalog.direction(booking.direction_id)
            service = direction.service(booking.service_id) if direction else None
            master = direction.master(booking.master_id) if direction else None
            if not service or not master:
                raise NotFound("услуга или мастер пропали из конфига")
            new_end = new_start + timedelta(minutes=service.duration)
            if not self._fits_schedule(master, service, new_start):
                raise SlotTaken("это время вне графика")
            await self._check_free(session, master.id, new_start, new_end, exclude_booking=booking.id)

            await self._unlock(session, booking.id)
            booking.moved_from = booking.start_at
            booking.start_at, booking.end_at = to_db(new_start), to_db(new_end)
            booking.booked_at = utcnow()
            booking.status = Status.CONFIRMED if direction.auto_confirm else Status.PENDING
            booking.decided_by = booking.decided_by_name = None
            booking.reminded_day = booking.reminded_soon = False
            await session.flush()
            await self._lock(session, booking)
        return booking

    async def decide(self, booking_id: int, admin_id: int, admin_name: str, confirm: bool) -> tuple[Booking, bool]:
        """Возвращает (запись, изменилась ли). Второе нажатие у другого админа ничего не меняет."""
        new_status = Status.CONFIRMED if confirm else Status.REJECTED
        async with self.sm() as session, session.begin():
            res = await session.execute(
                update(Booking).where(Booking.id == booking_id, Booking.status == Status.PENDING)
                .values(status=new_status, decided_by=admin_id, decided_by_name=admin_name))
            changed = res.rowcount == 1
            if changed and not confirm:
                await self._unlock(session, booking_id)
            booking = await session.get(Booking, booking_id, populate_existing=True)
            if not booking:
                raise NotFound("запись не найдена")
        return booking, changed

    # --- выборки -----------------------------------------------------------------------

    async def get(self, booking_id: int) -> Booking | None:
        async with self.sm() as session:
            return await session.get(Booking, booking_id)

    async def user_upcoming(self, user_id: int) -> list[Booking]:
        async with self.sm() as session:
            q = (select(Booking).where(Booking.user_id == user_id, Booking.status.in_(ACTIVE),
                                       Booking.end_at > utcnow()).order_by(Booking.start_at))
            return list((await session.scalars(q)).all())

    async def list_bookings(self, start: datetime, end: datetime, direction_id: str | None = None,
                            master_id: str | None = None, statuses=None) -> list[Booking]:
        async with self.sm() as session:
            q = select(Booking).where(Booking.start_at >= to_db(start), Booking.start_at < to_db(end))
            if direction_id:
                q = q.where(Booking.direction_id == direction_id)
            if master_id:
                q = q.where(Booking.master_id == master_id)
            if statuses:
                q = q.where(Booking.status.in_(statuses))
            return list((await session.scalars(q.order_by(Booking.start_at))).all())

    async def pending(self, direction_id: str | None = None, master_id: str | None = None) -> list[Booking]:
        now = self.now()
        return await self.list_bookings(now, now + timedelta(days=365), direction_id, master_id, [Status.PENDING])

    # --- закрытие времени админом ------------------------------------------------------

    async def master_grid(self, master: Master, day: date) -> list[tuple[datetime, str]]:
        """Сетка дня для админа: free / booked / closed по шагу записи."""
        shift = sl.shift_bounds(master, day, self.tz)
        if not shift:
            return []
        async with self.sm() as session:
            s, e = to_db(shift[0]), to_db(shift[1])
            bookings = (await session.execute(select(Booking.start_at, Booking.end_at).where(
                Booking.master_id == master.id, Booking.status.in_(ACTIVE),
                Booking.start_at < e, Booking.end_at > s))).all()
            closures = (await session.execute(select(Closure.start_at, Closure.end_at).where(
                Closure.master_id == master.id, Closure.start_at < e, Closure.end_at > s))).all()
        step = timedelta(minutes=self.step)
        grid, t = [], shift[0]
        while t < shift[1]:
            t_end, t0, t1 = t + step, to_db(t), to_db(t + step)
            if any(b0 < t1 and t0 < b1 for b0, b1 in bookings):
                state = "booked"
            elif any(c0 < t1 and t0 < c1 for c0, c1 in closures):
                state = "closed"
            else:
                state = "free"
            grid.append((t, state))
            t = t_end
        return grid

    async def toggle_closure(self, master: Master, start: datetime, admin_id: int) -> bool:
        """Закрыть/открыть одно окошко. Возвращает True, если теперь закрыто."""
        s, e = to_db(start), to_db(start + timedelta(minutes=self.step))
        async with self.sm() as session, session.begin():
            existing = (await session.scalars(select(Closure).where(
                Closure.master_id == master.id, Closure.start_at < e, Closure.end_at > s))).all()
            if existing:
                for c in existing:
                    await session.delete(c)
                return False
            session.add(Closure(master_id=master.id, start_at=s, end_at=e, created_by=admin_id))
        return True

    async def close_day(self, master: Master, day: date, admin_id: int) -> int:
        """Закрывает все свободные окошки дня. Записи не трогает, возвращает сколько их осталось."""
        grid = await self.master_grid(master, day)
        step = timedelta(minutes=self.step)
        async with self.sm() as session, session.begin():
            for t, state in grid:
                if state == "free":
                    session.add(Closure(master_id=master.id, start_at=to_db(t), end_at=to_db(t + step),
                                        created_by=admin_id))
        return sum(1 for _, state in grid if state == "booked")

    async def open_day(self, master: Master, day: date) -> None:
        s, e = (to_db(x) for x in self.day_range(day))
        async with self.sm() as session, session.begin():
            await session.execute(delete(Closure).where(
                Closure.master_id == master.id, Closure.start_at < e, Closure.end_at > s))

    # --- сообщения у админов -----------------------------------------------------------

    async def save_admin_message(self, booking_id: int, chat_id: int, message_id: int) -> None:
        async with self.sm() as session, session.begin():
            session.add(AdminMessage(booking_id=booking_id, chat_id=chat_id, message_id=message_id))

    async def admin_messages(self, booking_id: int) -> list[AdminMessage]:
        async with self.sm() as session:
            return list((await session.scalars(
                select(AdminMessage).where(AdminMessage.booking_id == booking_id))).all())

    async def drop_admin_messages(self, booking_id: int) -> None:
        async with self.sm() as session, session.begin():
            await session.execute(delete(AdminMessage).where(AdminMessage.booking_id == booking_id))
