from datetime import timedelta
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, Filter
from aiogram.types import CallbackQuery, Message, TelegramObject

from bot import texts
from bot.catalog import Catalog
from bot.config import Settings
from bot.db import ACTIVE, Booking
from bot.keyboards import admin as kb
from bot.keyboards.callbacks import AdminCb, DecisionCb
from bot.services import notify
from bot.services.booking import BookingError, BookingService
from bot.timeutil import fmt_day, from_db

router = Router(name="admin")
MAX_LINES = 40


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject, settings: Settings) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and user.id in settings.admin_ids


router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

MENU_TEXT = "<b>Админка</b>\nЧто смотрим?"


@router.message(F.text == texts.BTN_ADMIN)
@router.message(Command("admin"))
async def admin_menu(message: Message):
    await message.answer(MENU_TEXT, reply_markup=kb.admin_menu_kb())


@router.callback_query(AdminCb.filter(F.view == "menu"))
async def admin_menu_cb(callback: CallbackQuery):
    await callback.message.edit_text(MENU_TEXT, reply_markup=kb.admin_menu_kb())
    await callback.answer()


# --- реестр ------------------------------------------------------------------------------

def _line(b: Booking, catalog: Catalog, tz) -> str:
    direction = catalog.direction(b.direction_id)
    service = direction.service(b.service_id) if direction else None
    master = direction.master(b.master_id) if direction else None
    icon = texts.STATUS_ICONS.get(b.status, "")
    return (f"{icon} {from_db(b.start_at, tz):%H:%M} {escape(service.title if service else b.service_id)}"
            f" · {escape(master.name if master else b.master_id)}"
            f" · {escape(b.client_name)} {escape(b.phone)} (№{b.id})")


def registry_text(bookings: list[Booking], catalog: Catalog, tz, title: str) -> str:
    if not bookings:
        return f"<b>{title}</b>\nЗаписей нет"
    lines, current_day = [f"<b>{title}</b>: {len(bookings)}"], None
    for b in bookings[:MAX_LINES]:
        day = from_db(b.start_at, tz).date()
        if day != current_day:
            lines.append(f"\n<b>{fmt_day(day)}</b>")
            current_day = day
        lines.append(_line(b, catalog, tz))
    if len(bookings) > MAX_LINES:
        lines.append(f"\n...и ещё {len(bookings) - MAX_LINES}")
    return "\n".join(lines)


@router.callback_query(AdminCb.filter(F.view.in_({"today", "tomorrow", "week"})))
async def admin_registry(callback: CallbackQuery, callback_data: AdminCb, catalog: Catalog, svc: BookingService):
    today_start, _ = svc.day_range(svc.now().date())
    ranges = {
        "today": ("Сегодня", today_start, today_start + timedelta(days=1)),
        "tomorrow": ("Завтра", today_start + timedelta(days=1), today_start + timedelta(days=2)),
        "week": ("Ближайшие 7 дней", today_start, today_start + timedelta(days=7)),
    }
    title, start, end = ranges[callback_data.view]
    bookings = await svc.list_bookings(start, end, statuses=ACTIVE)
    await callback.message.edit_text(registry_text(bookings, catalog, svc.tz, title),
                                     reply_markup=kb.back_to_menu_kb())
    await callback.answer()


@router.callback_query(AdminCb.filter(F.view == "pending"))
async def admin_pending(callback: CallbackQuery, catalog: Catalog, svc: BookingService):
    bookings = await svc.pending()
    if not bookings:
        return await callback.answer("Ожидающих подтверждения нет", show_alert=True)
    await callback.answer()
    shown = bookings[:10]
    for b in shown:
        msg = await callback.message.answer(texts.booking_card(b, catalog, svc.tz, for_admin=True),
                                            reply_markup=kb.decision_kb(b.id))
        await svc.save_admin_message(b.id, msg.chat.id, msg.message_id)
    if len(bookings) > len(shown):
        await callback.message.answer(f"Показал {len(shown)} из {len(bookings)}, остальные после этих")


@router.callback_query(DecisionCb.filter())
async def admin_decision(callback: CallbackQuery, callback_data: DecisionCb, svc: BookingService, bot: Bot):
    confirm = callback_data.action == "ok"
    admin = callback.from_user
    try:
        booking, changed = await svc.decide(callback_data.id, admin.id, admin.full_name, confirm)
    except BookingError:
        return await callback.answer("Запись не найдена", show_alert=True)

    if not changed:
        who = f" ({booking.decided_by_name})" if booking.decided_by_name else ""
        await callback.answer(f"Уже обработано: {texts.STATUS_TITLES.get(booking.status)}{who}", show_alert=True)
    else:
        await callback.answer("Подтверждено" if confirm else "Отклонено")
        card = texts.booking_card(booking, svc.catalog, svc.tz)
        if confirm:
            text = f"Ваша запись подтверждена ✅\n\n{card}"
        else:
            direction = svc.catalog.direction(booking.direction_id)
            phone = f" или позвоните: {escape(direction.phone)}" if direction and direction.phone else ""
            text = (f"К сожалению, на это время записать не получится ❌\n\n{card}\n\n"
                    f"Выберите другое время через «Записаться»{phone}")
        await notify.send_safe(bot, booking.user_id, text)
    # обновляем карточку у всех админов, чтобы было видно, кто и что нажал
    await notify.refresh_admin_messages(bot, svc, booking)
