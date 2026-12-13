from datetime import date, datetime, time

from bot.services.slots import any_master_day_slots, booking_days, master_day_slots, pick_master
from tests.conftest import NOW, TZ

MON = date(2030, 1, 7)
SUN = date(2030, 1, 13)


def at(h, m=0, day=MON):
    return datetime.combine(day, time(h, m), tzinfo=TZ)


def starts(slots):
    return [s.start.strftime("%H:%M") for s in slots]


def test_day_off_gives_nothing(catalog):
    master = catalog.direction("barber").master("a")
    assert master_day_slots(master, SUN, 60, 30, [], TZ) == []


def test_step_and_shift_end(catalog):
    master = catalog.direction("barber").master("b")  # 12:00-20:00, без перерыва
    slots = master_day_slots(master, MON, 60, 30, [], TZ)
    assert starts(slots)[0] == "12:00"
    # последняя стрижка на час начинается в 19:00, в 19:30 уже не влезает
    assert starts(slots)[-1] == "19:00"
    assert len(slots) == 15


def test_break_is_skipped(catalog):
    master = catalog.direction("barber").master("a")  # 10-18, перерыв 13-14
    got = starts(master_day_slots(master, MON, 60, 30, [], TZ))
    assert "12:00" in got
    assert "12:30" not in got  # заехала бы на перерыв
    assert "13:00" not in got and "13:30" not in got
    assert "14:00" in got
    assert got[-1] == "17:00"


def test_long_service_does_not_cross_break_or_end(catalog):
    master = catalog.direction("barber").master("a")
    got = starts(master_day_slots(master, MON, 90, 30, [], TZ))
    assert "11:30" in got and "12:00" not in got
    assert got[-1] == "16:30"


def test_busy_is_shown_but_not_free(catalog):
    master = catalog.direction("barber").master("b")
    busy = [(at(14), at(15))]
    slots = {s.start.strftime("%H:%M"): s.free for s in master_day_slots(master, MON, 60, 30, busy, TZ)}
    assert slots["13:00"] is True
    assert slots["13:30"] is False  # пересекается с 14:00
    assert slots["14:00"] is False
    assert slots["14:30"] is False
    assert slots["15:00"] is True


def test_past_times_hidden(catalog):
    master = catalog.direction("barber").master("b")
    now = at(15, 10)
    got = starts(master_day_slots(master, MON, 30, 30, [], TZ, now=now))
    assert got[0] == "15:30"


def test_busy_in_other_timezone_is_converted(catalog):
    from zoneinfo import ZoneInfo
    master = catalog.direction("barber").master("b")
    utc = ZoneInfo("UTC")
    busy = [(datetime(2030, 1, 7, 11, 0, tzinfo=utc), datetime(2030, 1, 7, 12, 0, tzinfo=utc))]  # 14-15 мск
    slots = {s.start.strftime("%H:%M"): s.free for s in master_day_slots(master, MON, 60, 30, busy, TZ)}
    assert slots["14:00"] is False and slots["15:00"] is True


def test_any_master_merges(catalog):
    d = catalog.direction("barber")
    busy = {"a": [(at(10), at(18))], "b": []}
    slots = {s.start.strftime("%H:%M"): s.free for s in any_master_day_slots(d.masters, MON, 60, 30, busy, TZ)}
    assert slots["10:00"] is False  # Артём занят, Борис ещё не пришёл
    assert slots["12:00"] is True  # Борис свободен
    assert slots["19:00"] is True


def test_pick_master_prefers_less_busy(catalog):
    d = catalog.direction("barber")
    busy = {"a": [(at(10), at(11))], "b": []}
    assert pick_master(d.masters, at(15), 60, 30, busy, TZ).id == "b"
    # в 10 Артём занят, а Борис ещё не работает
    assert pick_master(d.masters, at(10), 60, 30, busy, TZ) is None


def test_booking_days():
    days = booking_days(NOW.date(), 14)
    assert len(days) == 14 and days[0] == MON and days[-1] == date(2030, 1, 20)
