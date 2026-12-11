from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.catalog import Catalog
from bot.config import Settings
from bot.handlers.booking import BookingForm, show_days
from bot.handlers.common import reset_flow
from bot.keyboards.callbacks import MyCb
from bot.keyboards.my import cancel_confirm_kb, my_booking_kb, my_list_kb
from bot.services import notify
from bot.services.booking import BookingError, BookingService, TooLate
from bot.timeutil import fmt_dt, from_db

router = Router(name="my")


async def _list_view(user_id: int, svc: BookingService) -> tuple[str, object]:
    bookings = await svc.user_upcoming(user_id)
    if not bookings:
        return "У вас пока нет предстоящих записей. Нажмите «Записаться», чтобы выбрать время", None
    return "Ваши записи (нажмите, чтобы открыть):", my_list_kb(bookings, svc.catalog, svc.tz)


@router.message(F.text == texts.BTN_MY)
@router.message(Command("my"))
async def my_bookings(message: Message, state: FSMContext, svc: BookingService):
    await reset_flow(state)
    text, markup = await _list_view(message.from_user.id, svc)
    await message.answer(text, reply_markup=markup)


@router.callback_query(MyCb.filter(F.action == "list"))
async def my_list(callback: CallbackQuery, svc: BookingService):
    text, markup = await _list_view(callback.from_user.id, svc)
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


async def show_booking(callback: CallbackQuery, booking_id: int, state: FSMContext, svc: BookingService):
    await reset_flow(state)
    booking = await svc.get(booking_id)
    if not booking or booking.user_id != callback.from_user.id:
        return await callback.answer("Запись не найдена", show_alert=True)
    text = texts.booking_card(booking, svc.catalog, svc.tz)
    can = svc.can_change(booking)
    if booking.is_active and not can:
        direction = svc.catalog.direction(booking.direction_id)
        phone = f": {escape(direction.phone)}" if direction and direction.phone else ""
        text += (f"\n\nДо записи меньше {svc.catalog.rules.change_hours} ч, отменить или перенести "
                 f"через бота уже нельзя. Если что-то случилось, позвоните{phone}")
    await callback.message.edit_text(text, reply_markup=my_booking_kb(booking.id, can))
    await callback.answer()


@router.callback_query(MyCb.filter(F.action == "open"))
async def my_open(callback: CallbackQuery, callback_data: MyCb, state: FSMContext, svc: BookingService):
    await show_booking(callback, callback_data.id, state, svc)


@router.callback_query(MyCb.filter(F.action == "cancel"))
async def my_cancel(callback: CallbackQuery, callback_data: MyCb, svc: BookingService):
    booking = await svc.get(callback_data.id)
    if not booking or booking.user_id != callback.from_user.id or not svc.can_change(booking):
        return await callback.answer("Эту запись уже нельзя отменить", show_alert=True)
    await callback.message.edit_reply_markup(reply_markup=cancel_confirm_kb(booking.id))
    await callback.answer("Точно отменить?")


@router.callback_query(MyCb.filter(F.action == "cancel_yes"))
async def my_cancel_yes(callback: CallbackQuery, callback_data: MyCb, svc: BookingService,
                        settings: Settings, bot: Bot):
    try:
        booking = await svc.cancel(callback_data.id, callback.from_user.id)
    except TooLate:
        return await callback.answer(f"До записи меньше {svc.catalog.rules.change_hours} ч, "
                                     f"отменить через бота уже нельзя", show_alert=True)
    except BookingError:
        return await callback.answer("Запись не найдена", show_alert=True)
    await callback.message.edit_text("Запись отменена. Будем рады видеть вас в другой раз)")
    await callback.answer()
    await notify.refresh_admin_messages(bot, svc, booking)
    when = fmt_dt(from_db(booking.start_at, svc.tz))
    await notify.notify_admins(bot, settings.admin_ids,
                               f"🚫 Клиент отменил запись №{booking.id} на {when}\n"
                               f"{escape(booking.client_name)}, {escape(booking.phone)}")


@router.callback_query(MyCb.filter(F.action == "move"))
async def my_move(callback: CallbackQuery, callback_data: MyCb, state: FSMContext,
                  catalog: Catalog, svc: BookingService):
    booking = await svc.get(callback_data.id)
    if not booking or booking.user_id != callback.from_user.id or not svc.can_change(booking):
        return await callback.answer("Эту запись уже нельзя перенести", show_alert=True)
    direction = catalog.direction(booking.direction_id)
    if not direction or not direction.service(booking.service_id) or not direction.master(booking.master_id):
        return await callback.answer("Услуга больше не доступна, позвоните нам", show_alert=True)
    await reset_flow(state)
    await state.set_state(BookingForm.choosing)
    await state.update_data(dir=booking.direction_id, svc=booking.service_id, master=booking.master_id,
                            reschedule=booking.id)
    await show_days(callback, state, catalog, svc)
