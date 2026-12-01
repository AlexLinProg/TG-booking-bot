"""Расчёт окошек. Чистые функции без базы, чтобы было легко тестировать."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bot.catalog import Master


def shift_bounds(master: Master, day: date, tz: ZoneInfo) -> tuple[datetime, datetime] | None:
    hours = master.hours(day.weekday())
    if not hours:
        return None
    return datetime.combine(day, hours[0], tzinfo=tz), datetime.combine(day, hours[1], tzinfo=tz)


def master_day_slots(master: Master, day: date, duration: int, step: int, tz: ZoneInfo) -> list[datetime]:
    """Все времена начала, куда услуга влезает целиком в смену."""
    shift = shift_bounds(master, day, tz)
    if not shift:
        return []
    length, step_td = timedelta(minutes=duration), timedelta(minutes=step)
    slots = []
    t = shift[0]
    while t + length <= shift[1]:
        slots.append(t)
        t += step_td
    return slots


def booking_days(today: date, days_ahead: int) -> list[date]:
    return [today + timedelta(days=i) for i in range(days_ahead)]
