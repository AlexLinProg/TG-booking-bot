"""Уведомления админам и клиентам."""
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.db import Booking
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
    text = booking_card(booking, svc.catalog, svc.tz, for_admin=True)
    for admin_id in admin_ids:
        await send_safe(bot, admin_id, text, reply_markup=decision_kb(booking.id))
