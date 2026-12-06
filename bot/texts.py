from html import escape

from bot.catalog import Catalog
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
    service = catalog.service(b.service_id)
    master = catalog.master(b.master_id)
    lines = []
    if for_admin:
        lines.append(f"<b>Новая запись №{b.id}</b>")
    lines += [
        f"📅 {fmt_dt(from_db(b.start_at, tz))}",
        f"🏷 {escape(service.title) if service else b.service_id}",
        f"👤 Мастер: {escape(master.name) if master else b.master_id}",
        f"💰 {price(b.price)}",
    ]
    if for_admin:
        user = f"@{escape(b.username)}" if b.username else f"id {b.user_id}"
        lines += [f"Клиент: {escape(b.client_name)} ({user})", f"Телефон: {escape(b.phone)}"]
    if b.comment:
        lines.append(f"Комментарий: {escape(b.comment)}")
    status = f"{STATUS_ICONS.get(b.status, '')} Статус: {STATUS_TITLES.get(b.status, b.status)}"
    if for_admin and b.decided_by_name and b.status in (Status.CONFIRMED, Status.REJECTED):
        who = "Подтвердил" if b.status == Status.CONFIRMED else "Отклонил"
        status += f"\n{who}: {escape(b.decided_by_name)}"
    lines.append(status)
    return "\n".join(lines)


def prices_text(catalog: Catalog) -> str:
    rows = [f"• {escape(s.title)} - {price(s.price)}, {duration(s.duration)}" for s in catalog.services]
    return "\n".join(rows)


def about_text(c: Catalog) -> str:
    rows = [f"<b>{escape(c.business_name)}</b>"]
    if c.about:
        rows.append(escape(c.about.strip()))
    if c.address:
        rows.append(f"📍 {escape(c.address)}")
    if c.phone:
        rows.append(f"📞 {escape(c.phone)}")
    if c.map_url:
        rows.append(f'🗺 <a href="{escape(c.map_url)}">Открыть на карте</a>')
    masters = ", ".join(escape(m.name) for m in c.masters)
    rows.append(f"Мастера: {masters}")
    return "\n".join(rows)
