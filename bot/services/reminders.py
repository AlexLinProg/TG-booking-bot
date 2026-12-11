"""Напоминания за сутки и за 2 часа.

Что уже отправлено, хранится в базе (флаги у записи), поэтому после перезапуска ничего не теряется
и не дублируется: цикл просто снова посмотрит, кому пора.
"""
import asyncio
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db import Booking, Status
from bot.timeutil import from_db, fmt_dt, utcnow

log = logging.getLogger(__name__)

DAY_BEFORE = timedelta(hours=24)
SOON = timedelta(hours=2)


def due_kind(booking: Booking, now: datetime) -> str | None:
    """'day', 'soon' или None. now и время записи в UTC без tzinfo, как в базе."""
    if booking.status != Status.CONFIRMED:
        return None
    left = booking.start_at - now
    if left <= timedelta(0):
        return None
    lead = booking.start_at - booking.booked_at
    if left <= SOON:
        # если записались меньше чем за 2 часа, напоминать смысла нет
        return "soon" if not booking.reminded_soon and lead > SOON else None
    if left <= DAY_BEFORE:
        return "day" if not booking.reminded_day and lead > DAY_BEFORE else None
    return None


async def fetch_due(session: AsyncSession, now: datetime) -> list[tuple[Booking, str]]:
    q = select(Booking).where(
        Booking.status == Status.CONFIRMED,
        Booking.start_at > now, Booking.start_at <= now + DAY_BEFORE,
        or_(Booking.reminded_day.is_(False), Booking.reminded_soon.is_(False)))
    out = []
    for b in (await session.scalars(q)).all():
        kind = due_kind(b, now)
        if kind:
            out.append((b, kind))
    return out


def mark_sent(booking: Booking, kind: str) -> None:
    booking.reminded_day = True
    if kind == "soon":
        booking.reminded_soon = True


def reminder_text(booking: Booking, catalog, tz) -> str:
    direction = catalog.direction(booking.direction_id)
    service = direction.service(booking.service_id) if direction else None
    master = direction.master(booking.master_id) if direction else None
    when = fmt_dt(from_db(booking.start_at, tz))
    lines = [f"Напоминаю: {when} у вас запись" + (f" на «{service.title}»" if service else "")]
    if master:
        lines.append(f"Мастер: {master.name}")
    if direction and direction.address:
        lines.append(f"Адрес: {direction.address}")
    lines.append("Если планы поменялись, загляните в «Мои записи»")
    return "\n".join(lines)


async def send_due(bot: Bot, sessionmaker, catalog, tz) -> int:
    sent = 0
    async with sessionmaker() as session:
        for booking, kind in await fetch_due(session, utcnow()):
            try:
                await bot.send_message(booking.user_id, reminder_text(booking, catalog, tz))
                sent += 1
            except TelegramAPIError as e:
                # клиент заблокировал бота и тп, второй раз пробовать не будем
                log.warning("напоминание по записи %s не ушло: %s", booking.id, e)
            mark_sent(booking, kind)
            await session.commit()
    return sent


async def reminder_loop(bot: Bot, sessionmaker, catalog, tz, interval: int = 60) -> None:
    while True:
        try:
            await send_due(bot, sessionmaker, catalog, tz)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("ошибка в цикле напоминаний")
        await asyncio.sleep(interval)
