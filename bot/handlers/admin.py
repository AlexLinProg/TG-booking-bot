from aiogram import Bot, Router
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, TelegramObject

from bot import texts
from bot.config import Settings
from bot.keyboards.callbacks import DecisionCb
from bot.services import notify
from bot.services.booking import BookingError, BookingService

router = Router(name="admin")


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject, settings: Settings) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and user.id in settings.admin_ids


router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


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
            phone = f" или позвоните: {svc.catalog.phone}" if svc.catalog.phone else ""
            text = (f"К сожалению, на это время записать не получится ❌\n\n{card}\n\n"
                    f"Выберите другое время через «Записаться»{phone}")
        await notify.send_safe(bot, booking.user_id, text)
    # обновляем карточку у всех админов, чтобы было видно, кто и что нажал
    await notify.refresh_admin_messages(bot, svc, booking)
