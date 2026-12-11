"""Уведомления админам и клиентам."""
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest

from bot.db import Booking, Status
from bot.keyboards.admin import decision_kb
from bot.services.booking import BookingService
from bot.texts import booking_card

log = logging.getLogger(__name__)


async def send_safe(bot: Bot, chat_id: int, text: str, **kwargs):
    try:
        return await bot.send_message(chat_id, text, **kwargs)
    except TelegramAPIError as e:
        log.warning("не смог написать в %s: %s", chat_id, e)
        return None


async def announce_booking(bot: Bot, svc: BookingService, admin_ids: set[int], booking: Booking) -> None:
    """Новая запись или перенос: всем админам карточку, с кнопками, если ждёт подтверждения."""
    # старые сообщения (до переноса) больше не актуальны, обновим их и забудем
    await refresh_admin_messages(bot, svc, booking)
    await svc.drop_admin_messages(booking.id)
    text = booking_card(booking, svc.catalog, svc.tz, for_admin=True)
    markup = decision_kb(booking.id) if booking.status == Status.PENDING else None
    for admin_id in admin_ids:
        msg = await send_safe(bot, admin_id, text, reply_markup=markup)
        if msg:
            await svc.save_admin_message(booking.id, msg.chat.id, msg.message_id)


async def refresh_admin_messages(bot: Bot, svc: BookingService, booking: Booking) -> None:
    """Переписывает карточку у всех админов: кто подтвердил, отменил и тп. Кнопки остаются только у ожидающих."""
    text = booking_card(booking, svc.catalog, svc.tz, for_admin=True)
    markup = decision_kb(booking.id) if booking.status == Status.PENDING else None
    for m in await svc.admin_messages(booking.id):
        try:
            await bot.edit_message_text(text, chat_id=m.chat_id, message_id=m.message_id, reply_markup=markup)
        except TelegramBadRequest as e:
            if "not modified" not in str(e):
                log.warning("не смог обновить сообщение %s у %s: %s", m.message_id, m.chat_id, e)
        except TelegramAPIError as e:
            log.warning("не смог обновить сообщение %s у %s: %s", m.message_id, m.chat_id, e)


async def notify_admins(bot: Bot, admin_ids: set[int], text: str) -> None:
    for admin_id in admin_ids:
        await send_safe(bot, admin_id, text)
