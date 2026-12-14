import asyncio
from datetime import date, datetime, time

import pytest

from bot.db import Status
from bot.services.booking import SlotTaken, TooLate
from tests.conftest import PHONE, TZ

MON = date(2030, 1, 7)


def at(h, m=0, day=MON):
    return datetime.combine(day, time(h, m), tzinfo=TZ)


async def make(svc, catalog, start, master="b", service="cut", user=1, direction="barber"):
    d = catalog.direction(direction)
    return await svc.book(user_id=user, username=None, direction=d, service=d.service(service), master_id=master,
                          start=start, client_name="Иван", phone=PHONE)


async def test_book_and_conflict(svc, catalog):
    b = await make(svc, catalog, at(14))
    assert b.status == Status.PENDING and b.master_id == "b"
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(14), user=2)
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(14, 30), service="beard", user=2)  # внутри чужой записи
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(13, 30), user=2)  # хвост залезает на 14:00
    # впритык после можно
    await make(svc, catalog, at(15), user=2)


async def test_other_master_same_time_ok(svc, catalog):
    await make(svc, catalog, at(14), master="b")
    await make(svc, catalog, at(14), master="a", user=2)


async def test_outside_schedule_rejected(svc, catalog):
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(13), master="a")  # перерыв
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(17, 30), master="a")  # не влезает до конца смены


async def test_parallel_booking_only_one_wins(svc, catalog):
    results = await asyncio.gather(*[make(svc, catalog, at(16), user=i) for i in range(5)],
                                   return_exceptions=True)
    ok = [r for r in results if not isinstance(r, Exception)]
    assert len(ok) == 1
    assert all(isinstance(r, SlotTaken) for r in results if isinstance(r, Exception))


async def test_any_master_picks_free_one(svc, catalog):
    await make(svc, catalog, at(14), master="a")
    b = await make(svc, catalog, at(14), master=None, user=2)
    assert b.master_id == "b"
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(14), master=None, user=3)


async def test_slots_show_busy(svc, catalog):
    d = catalog.direction("barber")
    await make(svc, catalog, at(14))
    slots = {s.start.strftime("%H:%M"): s.free for s in await svc.day_slots(d, d.service("cut"), "b", MON)}
    assert slots["14:00"] is False and slots["15:00"] is True


async def test_cancel_frees_slot(svc, catalog):
    b = await make(svc, catalog, at(14))
    with pytest.raises(Exception):
        await svc.cancel(b.id, user_id=999)  # чужую не отменить
    cancelled = await svc.cancel(b.id, user_id=1)
    assert cancelled.status == Status.CANCELLED
    await make(svc, catalog, at(14), user=2)


async def test_cancel_too_late(svc, catalog):
    b = await make(svc, catalog, at(12))  # NOW = 9:00, до записи 3 часа, это ещё можно
    assert svc.can_change(b)
    b2 = await make(svc, catalog, at(11, 30), master="a", service="beard", user=2)  # 2.5 часа
    with pytest.raises(TooLate):
        await svc.cancel(b2.id, user_id=2)


async def test_reschedule(svc, catalog):
    b = await make(svc, catalog, at(14))
    b, _ = await svc.decide(b.id, 100, "Админ", confirm=True)
    moved = await svc.reschedule(b.id, 1, at(17))
    assert moved.status == Status.PENDING and moved.decided_by is None
    assert moved.moved_from is not None
    await make(svc, catalog, at(14), user=2)  # старое время освободилось
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(17), user=3)


async def test_reschedule_onto_own_time_overlap(svc, catalog):
    b = await make(svc, catalog, at(14))
    # сдвиг на полчаса пересекается со своей же записью, это не конфликт
    moved = await svc.reschedule(b.id, 1, at(14, 30))
    assert moved.start_at.hour == 11 and moved.start_at.minute == 30  # UTC


async def test_decide_only_once(svc, catalog):
    b = await make(svc, catalog, at(14))
    first, changed = await svc.decide(b.id, 100, "Аня", confirm=True)
    assert changed and first.status == Status.CONFIRMED and first.decided_by_name == "Аня"
    second, changed = await svc.decide(b.id, 200, "Олег", confirm=False)
    assert not changed and second.status == Status.CONFIRMED and second.decided_by_name == "Аня"


async def test_reject_frees_slot(svc, catalog):
    b = await make(svc, catalog, at(14))
    await svc.decide(b.id, 100, "Аня", confirm=False)
    await make(svc, catalog, at(14), user=2)


async def test_auto_confirm(svc, catalog):
    b = await make(svc, catalog, at(10), master="s", service="oil", direction="auto")
    assert b.status == Status.CONFIRMED


async def test_closure_blocks_and_opens(svc, catalog):
    d = catalog.direction("barber")
    master = d.master("b")
    assert await svc.toggle_closure(master, at(14), admin_id=100) is True
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(13, 30))
    slots = {s.start.strftime("%H:%M"): s.free for s in await svc.day_slots(d, d.service("beard"), "b", MON)}
    assert slots["14:00"] is False and slots["14:30"] is True
    assert await svc.toggle_closure(master, at(14), admin_id=100) is False
    await make(svc, catalog, at(14))


async def test_close_day_keeps_bookings(svc, catalog):
    master = catalog.direction("barber").master("b")
    await make(svc, catalog, at(14))
    left = await svc.close_day(master, MON, admin_id=100)
    assert left == 2  # стрижка на час = две клетки по 30 минут
    grid = dict((t.strftime("%H:%M"), s) for t, s in await svc.master_grid(master, MON))
    assert grid["12:00"] == "closed" and grid["14:00"] == "booked"
    with pytest.raises(SlotTaken):
        await make(svc, catalog, at(16), user=2)
    await svc.open_day(master, MON)
    await make(svc, catalog, at(16), user=2)


async def test_days_overview(svc, catalog):
    d = catalog.direction("barber")
    days = {i.day: i.state for i in await svc.days_overview(d, d.service("cut"), "b")}
    assert days[MON] == "free"
    assert days[date(2030, 1, 8)] == "off"  # у Бориса вторник выходной
    assert days[date(2030, 1, 12)] == "free"  # суббота


async def test_list_and_filter(svc, catalog):
    await make(svc, catalog, at(14), master="b")
    await make(svc, catalog, at(15), master="a", user=2)
    await make(svc, catalog, at(10), master="s", service="oil", direction="auto", user=3)
    day = svc.day_range(MON)
    assert len(await svc.list_bookings(*day)) == 3
    assert len(await svc.list_bookings(*day, direction_id="barber")) == 2
    assert len(await svc.list_bookings(*day, direction_id="barber", master_id="a")) == 1
    assert len(await svc.pending()) == 2  # автосервис подтверждается сам
