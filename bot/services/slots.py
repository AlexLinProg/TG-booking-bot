"""Расчёт окошек. Чистые функции без базы, чтобы было легко тестировать."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bot.catalog import Master

Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class Slot:
    start: datetime
    free: bool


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


def master_day_slots(master: Master, day: date, duration: int, step: int, busy: list[Interval],
                     tz: ZoneInfo, now: datetime | None = None) -> list[Slot]:
    """Все времена начала, куда услуга влезает целиком: в смену и мимо перерыва.

    Занятое (записи и закрытое админом) остаётся в списке с free=False, клиент его видит, но не нажмёт.
    """
    shift = shift_bounds(master, day, tz)
    if not shift:
        return []
    brk = break_bounds(master, day, tz)
    busy = [(b0.astimezone(tz), b1.astimezone(tz)) for b0, b1 in busy]
    length, step_td = timedelta(minutes=duration), timedelta(minutes=step)

    slots = []
    t = shift[0]
    while t + length <= shift[1]:
        end = t + length
        skip = (brk and overlaps(t, end, *brk)) or (now is not None and t <= now)
        if not skip:
            slots.append(Slot(t, not any(overlaps(t, end, b0, b1) for b0, b1 in busy)))
        t += step_td
    return slots


def any_master_day_slots(masters: list[Master], day: date, duration: int, step: int,
                         busy: dict[str, list[Interval]], tz: ZoneInfo,
                         now: datetime | None = None) -> list[Slot]:
    """Для «любой свободный мастер»: время свободно, если свободен хоть кто-то."""
    merged: dict[datetime, bool] = {}
    for m in masters:
        for s in master_day_slots(m, day, duration, step, busy.get(m.id, []), tz, now):
            merged[s.start] = merged.get(s.start, False) or s.free
    return [Slot(t, free) for t, free in sorted(merged.items())]


def pick_master(masters: list[Master], start: datetime, duration: int, step: int,
                busy: dict[str, list[Interval]], tz: ZoneInfo) -> Master | None:
    """Из свободных на это время берём того, у кого в этот день меньше записей."""
    candidates = []
    for m in masters:
        slots = master_day_slots(m, start.date(), duration, step, busy.get(m.id, []), tz)
        if any(s.start == start and s.free for s in slots):
            candidates.append((len(busy.get(m.id, [])), m))
    if not candidates:
        return None
    return min(candidates, key=lambda c: c[0])[1]


def booking_days(today: date, days_ahead: int) -> list[date]:
    return [today + timedelta(days=i) for i in range(days_ahead)]
