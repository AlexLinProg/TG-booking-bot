from html import escape

from bot.catalog import Catalog, Direction
from bot.db import Booking, Status
from bot.timeutil import fmt_dt, from_db

BTN_BOOK = "Записаться"
BTN_MY = "Мои записи"
BTN_PRICES = "Цены"
BTN_ABOUT = "О нас"
BTN_ADMIN = "Админка"
BTN_CANCEL = "Отмена"
BTN_SKIP = "Пропустить"

STATUS_TITLES = {
    Status.PENDING: "ожидает подтверждения",
    Status.CONFIRMED: "подтверждена",
    Status.REJECTED: "отклонена",
    Status.CANCELLED: "отменена",
}

STATUS_ICONS = {Status.PENDING: "⏳", Status.CONFIRMED: "✅", Status.REJECTED: "❌", Status.CANCELLED: "🚫"}


def price(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} ч {m} мин"
    return f"{h} ч" if h else f"{m} мин"


def booking_card(b: Booking, catalog: Catalog, tz, for_admin: bool = False) -> str:
    direction = catalog.direction(b.direction_id)
    service = direction.service(b.service_id) if direction else None
    master = direction.master(b.master_id) if direction else None
    lines = []
    if for_admin:
        title = "Перенос записи" if b.moved_from else "Новая запись"
        lines.append(f"<b>{title} №{b.id}</b>")
    lines += [
        f"📅 {fmt_dt(from_db(b.start_at, tz))}",
        f"🏷 {escape(direction.title) if direction else b.direction_id}: "
        f"{escape(service.title) if service else b.service_id}",
        f"👤 Мастер: {escape(master.name) if master else b.master_id}",
        f"💰 {price(b.price)}",
    ]
    if b.moved_from:
        lines.append(f"↪ Перенесена с {fmt_dt(from_db(b.moved_from, tz))}")
    if for_admin:
        user = f"@{escape(b.username)}" if b.username else f"id {b.user_id}"
        lines += [f"Клиент: {escape(b.client_name)} ({user})", f"Телефон: {escape(b.phone)}"]
    if b.extra:
        labels = {}
        if direction and service:
            labels = {f.key: f.label for f in direction.form_for(service)}
        for key, value in b.extra.items():
            lines.append(f"{escape(labels.get(key, key))}: {escape(str(value))}")
    if b.comment:
        lines.append(f"Комментарий: {escape(b.comment)}")
    status = f"{STATUS_ICONS.get(b.status, '')} Статус: {STATUS_TITLES.get(b.status, b.status)}"
    if for_admin and b.decided_by_name and b.status in (Status.CONFIRMED, Status.REJECTED):
        who = "Подтвердил" if b.status == Status.CONFIRMED else "Отклонил"
        status += f"\n{who}: {escape(b.decided_by_name)}"
    lines.append(status)
    return "\n".join(lines)


def prices_text(catalog: Catalog) -> str:
    parts = []
    for d in catalog.directions:
        rows = [f"<b>{escape(d.title)}</b>"]
        rows += [f"• {escape(s.title)} - {price(s.price)}, {duration(s.duration)}" for s in d.services]
        parts.append("\n".join(rows))
    return "\n\n".join(parts)


def about_text(d: Direction) -> str:
    rows = [f"<b>{escape(d.title)}</b>"]
    if d.about:
        rows.append(escape(d.about.strip()))
    if d.address:
        rows.append(f"📍 {escape(d.address)}")
    if d.phone:
        rows.append(f"📞 {escape(d.phone)}")
    if d.map_url:
        rows.append(f'🗺 <a href="{escape(d.map_url)}">Открыть на карте</a>')
    masters = ", ".join(escape(m.name) for m in d.masters)
    rows.append(f"Мастера: {masters}")
    return "\n".join(rows)
