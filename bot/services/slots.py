"""Расчёт окошек. Чистые функции без базы, чтобы было легко тестировать."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bot.catalog import Master


Interval = tuple[datetime, datetime]


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


def shift_bounds(master: Master, day: date, tz: ZoneInfo) -> Interval | None:
    hours = master.hours(day.weekday())
    if not hours:
        return None
    return datetime.combine(day, hours[0], tzinfo=tz), datetime.combine(day, hours[1], tzinfo=tz)


def break_bounds(master: Master, day: date, tz: ZoneInfo) -> Interval | None:
    brk = master.break_range()
    if not brk:
        return None
    return datetime.combine(day, brk[0], tzinfo=tz), datetime.combine(day, brk[1], tzinfo=tz)


def master_day_slots(master: Master, day: date, duration: int, step: int, tz: ZoneInfo,
                     now: datetime | None = None) -> list[datetime]:
    """Все времена начала, куда услуга влезает целиком: в смену и мимо перерыва."""
    shift = shift_bounds(master, day, tz)
    if not shift:
        return []
    brk = break_bounds(master, day, tz)
    length, step_td = timedelta(minutes=duration), timedelta(minutes=step)
    slots = []
    t = shift[0]
    while t + length <= shift[1]:
        skip = (brk and overlaps(t, t + length, *brk)) or (now is not None and t <= now)
        if not skip:
            slots.append(t)
        t += step_td
    return slots


def booking_days(today: date, days_ahead: int) -> list[date]:
    return [today + timedelta(days=i) for i in range(days_ahead)]
