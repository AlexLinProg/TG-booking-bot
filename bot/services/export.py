from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from bot.catalog import Catalog
from bot.db import Booking
from bot.texts import STATUS_TITLES
from bot.timeutil import from_db

COLUMNS = [("№", 7), ("Дата", 12), ("Время", 8), ("Направление", 16), ("Услуга", 24), ("Мастер", 14),
           ("Клиент", 18), ("Телефон", 15), ("Цена, ₽", 10), ("Статус", 16), ("Подтвердил", 14),
           ("Комментарий", 30), ("Доп. поля", 30), ("Создана", 17)]


def booking_row(b: Booking, catalog: Catalog, tz) -> list:
    direction = catalog.direction(b.direction_id)
    service = direction.service(b.service_id) if direction else None
    master = direction.master(b.master_id) if direction else None
    start = from_db(b.start_at, tz)
    extra = "; ".join(f"{k}: {v}" for k, v in (b.extra or {}).items())
    return [b.id, start.strftime("%d.%m.%Y"), start.strftime("%H:%M"),
            direction.title if direction else b.direction_id,
            service.title if service else b.service_id,
            master.name if master else b.master_id,
            b.client_name, b.phone, b.price, STATUS_TITLES.get(b.status, b.status),
            b.decided_by_name or "", b.comment or "", extra,
            from_db(b.created_at, tz).strftime("%d.%m.%Y %H:%M")]


def build_xlsx(bookings: list[Booking], catalog: Catalog, tz, title: str = "Записи") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append([c[0] for c in COLUMNS])
    for i, (_, width) in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEBF7")
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = width
    for b in bookings:
        ws.append(booking_row(b, catalog, tz))
    ws.freeze_panes = "A2"
    if bookings:
        ws.auto_filter.ref = ws.dimensions
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
