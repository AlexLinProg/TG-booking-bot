from datetime import datetime, timedelta

from bot.db import Booking, Status
from bot.services.reminders import due_kind, fetch_due, mark_sent
from tests.conftest import PHONE

NOW = datetime(2030, 1, 7, 6, 0)  # UTC


def booking(hours_left, booked_hours_before=72, status=Status.CONFIRMED, day=False, soon=False):
    start = NOW + timedelta(hours=hours_left)
    return Booking(user_id=1, direction_id="barber", service_id="cut", master_id="b", start_at=start,
                   end_at=start + timedelta(hours=1), price=1500, status=status, client_name="Иван",
                   phone=PHONE, booked_at=start - timedelta(hours=booked_hours_before),
                   reminded_day=day, reminded_soon=soon, extra={})


def test_due_kind():
    assert due_kind(booking(30), NOW) is None
    assert due_kind(booking(23), NOW) == "day"
    assert due_kind(booking(23, day=True), NOW) is None
    assert due_kind(booking(1.5), NOW) == "soon"
    assert due_kind(booking(1.5, day=True), NOW) == "soon"
    assert due_kind(booking(1.5, soon=True), NOW) is None
    assert due_kind(booking(-1), NOW) is None


def test_no_reminders_for_unconfirmed():
    assert due_kind(booking(1.5, status=Status.PENDING), NOW) is None
    assert due_kind(booking(1.5, status=Status.CANCELLED), NOW) is None


def test_fresh_booking_not_reminded():
    # записались за 5 часов: напоминание «за сутки» не нужно, за 2 часа нужно
    assert due_kind(booking(4, booked_hours_before=5), NOW) is None
    assert due_kind(booking(1.5, booked_hours_before=5), NOW) == "soon"
    # записались за час: никаких напоминаний
    assert due_kind(booking(0.5, booked_hours_before=1), NOW) is None


def test_mark_sent():
    b = booking(1.5)
    mark_sent(b, "soon")
    assert b.reminded_day and b.reminded_soon
    b = booking(20)
    mark_sent(b, "day")
    assert b.reminded_day and not b.reminded_soon


async def test_fetch_due_survives_restart(svc):
    # «перезапуск» = новая сессия: что отправлено, лежит в базе
    async with svc.sm() as session:
        session.add_all([booking(20), booking(1), booking(50), booking(1, status=Status.PENDING),
                         booking(20, day=True)])
        await session.commit()
    async with svc.sm() as session:
        due = await fetch_due(session, NOW)
        assert sorted(k for _, k in due) == ["day", "soon"]
        for b, kind in due:
            mark_sent(b, kind)
        await session.commit()
    async with svc.sm() as session:
        assert await fetch_due(session, NOW) == []
