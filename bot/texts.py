from html import escape

from bot.catalog import Catalog

BTN_BOOK = "Записаться"
BTN_MY = "Мои записи"
BTN_PRICES = "Цены"
BTN_ABOUT = "О нас"
BTN_CANCEL = "Отмена"
BTN_SKIP = "Пропустить"


def price(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} ч {m} мин"
    return f"{h} ч" if h else f"{m} мин"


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
