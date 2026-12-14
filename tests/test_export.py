from datetime import datetime
from io import BytesIO

from openpyxl import load_workbook

from bot.db import Booking, Status
from bot.services.export import COLUMNS, build_xlsx
from tests.conftest import PHONE, TZ


def booking(**kw):
    data = dict(id=7, user_id=1, username="ivan", direction_id="auto", service_id="oil", master_id="s",
                start_at=datetime(2030, 1, 7, 7, 0), end_at=datetime(2030, 1, 7, 7, 30), price=1200,
                status=Status.CONFIRMED, client_name="Иван", phone=PHONE, comment="без звонка",
                extra={"car": "Kia Rio", "year": "2016"}, created_at=datetime(2030, 1, 1, 12, 0),
                decided_by_name="Аня")
    data.update(kw)
    return Booking(**data)


def test_xlsx_rows(catalog):
    raw = build_xlsx([booking(), booking(id=8, status=Status.PENDING, extra={}, comment=None)], catalog, TZ)
    ws = load_workbook(BytesIO(raw)).active
    rows = list(ws.iter_rows(values_only=True))
    assert list(rows[0]) == [c[0] for c in COLUMNS]
    assert len(rows) == 3
    first = dict(zip(rows[0], rows[1]))
    assert first["Дата"] == "07.01.2030" and first["Время"] == "10:00"  # из UTC в Москву
    assert first["Направление"] == "Автосервис" and first["Услуга"] == "Масло"
    assert first["Мастер"] == "Сергей" and first["Цена, ₽"] == 1200
    assert first["Статус"] == "подтверждена" and first["Подтвердил"] == "Аня"
    assert "Kia Rio" in first["Доп. поля"]
    assert dict(zip(rows[0], rows[2]))["Статус"] == "ожидает подтверждения"


def test_xlsx_empty(catalog):
    ws = load_workbook(BytesIO(build_xlsx([], catalog, TZ))).active
    assert ws.max_row == 1


def test_xlsx_unknown_service_does_not_crash(catalog):
    raw = build_xlsx([booking(direction_id="gone", service_id="x", master_id="y")], catalog, TZ)
    row = list(load_workbook(BytesIO(raw)).active.iter_rows(min_row=2, values_only=True))[0]
    assert "gone" in row and "x" in row
