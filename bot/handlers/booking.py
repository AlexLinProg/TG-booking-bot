from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.catalog import Catalog, Service
from bot.keyboards import booking as kb
from bot.keyboards.callbacks import BackCb, DayCb, MasterCb, SummaryCb, SvcCb, TimeCb
from bot.keyboards.common import cancel_kb, main_menu, phone_kb
from bot.services.slots import booking_days, master_day_slots
from bot.services.validation import normalize_phone, validate_name
from bot.timeutil import fmt_day, fmt_dt

router = Router(name="booking")

STALE = "Кнопка устарела, нажмите «Записаться» ещё раз"


class BookingForm(StatesGroup):
    choosing = State()
    name = State()
    phone = State()
    comment = State()
    confirm = State()


def _service(data: dict, catalog: Catalog) -> Service | None:
    return catalog.service(data.get("svc", ""))


def _start(data: dict, tz) -> datetime:
    return datetime.strptime(data["day"] + data["time"], "%Y%m%d%H%M").replace(tzinfo=tz)


async def _edit(callback: CallbackQuery, text: str, markup=None) -> None:
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


@router.message(F.text == texts.BTN_BOOK)
@router.message(Command("book"))
async def start_booking(message: Message, state: FSMContext, catalog: Catalog):
    await state.clear()
    await state.set_state(BookingForm.choosing)
    await message.answer("Выберите услугу:", reply_markup=kb.services_kb(catalog))


@router.callback_query(SvcCb.filter())
async def pick_service(callback: CallbackQuery, callback_data: SvcCb, state: FSMContext, catalog: Catalog):
    service = catalog.service(callback_data.id)
    if not service:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(svc=service.id)
    await _edit(callback, f"<b>{escape(service.title)}</b>, {texts.price(service.price)}\nК кому записать?",
                kb.masters_kb(catalog))


@router.callback_query(MasterCb.filter())
async def pick_master(callback: CallbackQuery, callback_data: MasterCb, state: FSMContext, catalog: Catalog,
                      tz: ZoneInfo):
    service = _service(await state.get_data(), catalog)
    master = catalog.master(callback_data.id)
    if not service or not master:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(master=master.id)
    await _show_days(callback, state, catalog, tz)


async def _show_days(callback: CallbackQuery, state: FSMContext, catalog: Catalog, tz: ZoneInfo):
    data = await state.get_data()
    service, master = _service(data, catalog), catalog.master(data.get("master", ""))
    days = booking_days(datetime.now(tz).date(), catalog.rules.days_ahead)
    await _edit(callback, f"{escape(service.title)} · мастер: {escape(master.name)}\nВыберите день (✖ выходной):",
                kb.days_kb([(d, master.hours(d.weekday()) is not None) for d in days]))


@router.callback_query(DayCb.filter())
async def pick_day(callback: CallbackQuery, callback_data: DayCb, state: FSMContext, catalog: Catalog,
                   tz: ZoneInfo):
    if not _service(await state.get_data(), catalog):
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(day=callback_data.d)
    await _show_times(callback, state, catalog, tz)


async def _show_times(callback: CallbackQuery, state: FSMContext, catalog: Catalog, tz: ZoneInfo):
    data = await state.get_data()
    service, master = _service(data, catalog), catalog.master(data.get("master", ""))
    day = datetime.strptime(data["day"], "%Y%m%d").date()
    slots = master_day_slots(master, day, service.duration, catalog.rules.slot_step, tz, datetime.now(tz))
    if not slots:
        return await _edit(callback, f"На {fmt_day(day)} свободного времени уже нет, выберите другой день",
                           kb.times_kb([]))
    await _edit(callback, f"{escape(service.title)} · {fmt_day(day)}\nМастер: {escape(master.name)}\n"
                          f"Свободное время:", kb.times_kb(slots))


@router.callback_query(TimeCb.filter())
async def pick_time(callback: CallbackQuery, callback_data: TimeCb, state: FSMContext, catalog: Catalog,
                    tz: ZoneInfo):
    data = await state.get_data()
    service = _service(data, catalog)
    if not service or "day" not in data:
        return await callback.answer(STALE, show_alert=True)
    start = datetime.strptime(data["day"] + callback_data.t, "%Y%m%d%H%M").replace(tzinfo=tz)
    await state.update_data(time=callback_data.t)
    if data.get("form_done"):
        await state.set_state(BookingForm.confirm)
        await callback.answer()
        return await _send_summary(callback.message, state, catalog, tz, edit=True)

    await callback.message.edit_text(f"{escape(service.title)}, {fmt_dt(start)}")
    await callback.answer()
    await _ask_name(callback.message, state, callback.from_user.first_name)


@router.callback_query(BackCb.filter())
async def go_back(callback: CallbackQuery, callback_data: BackCb, state: FSMContext, catalog: Catalog,
                  tz: ZoneInfo):
    if callback_data.to == "services":
        return await _edit(callback, "Выберите услугу:", kb.services_kb(catalog))
    service = _service(await state.get_data(), catalog)
    if callback_data.to == "masters" and service:
        return await _edit(callback, f"<b>{escape(service.title)}</b>, {texts.price(service.price)}\n"
                                     f"К кому записать?", kb.masters_kb(catalog))
    if callback_data.to == "days" and service:
        return await _show_days(callback, state, catalog, tz)
    await callback.answer()


# --- анкета ------------------------------------------------------------------------------

async def _ask_name(message: Message, state: FSMContext, suggestion: str | None):
    await state.set_state(BookingForm.name)
    await state.update_data(form_done=False)
    hint = suggestion if suggestion and validate_name(suggestion) else None
    await message.answer("Как к вам обращаться? Напишите имя" + (" или нажмите кнопку" if hint else ""),
                         reply_markup=cancel_kb(hint))


@router.message(BookingForm.name, F.text)
async def got_name(message: Message, state: FSMContext):
    name = validate_name(message.text)
    if not name:
        return await message.answer("Имя должно быть буквами, от 2 до 50 символов. Попробуйте ещё раз")
    await state.update_data(name=name)
    await state.set_state(BookingForm.phone)
    await message.answer("Телефон для связи: нажмите кнопку ниже или напишите номер, например +7 (XXX) XXX-XX-XX",
                         reply_markup=phone_kb())


@router.message(BookingForm.phone, F.contact)
async def got_contact(message: Message, state: FSMContext):
    raw = message.contact.phone_number
    phone = normalize_phone(raw if raw.startswith("+") else "+" + raw)
    if not phone:
        return await message.answer("Не смог разобрать номер из контакта, напишите его вручную")
    await _phone_ok(message, state, phone)


@router.message(BookingForm.phone, F.text)
async def got_phone_text(message: Message, state: FSMContext):
    phone = normalize_phone(message.text)
    if not phone:
        return await message.answer("Не похоже на номер телефона. Пример: +7 (XXX) XXX-XX-XX или 8XXXXXXXXXX")
    await _phone_ok(message, state, phone)


async def _phone_ok(message: Message, state: FSMContext, phone: str):
    await state.update_data(phone=phone)
    await state.set_state(BookingForm.comment)
    await message.answer("Комментарий для мастера? Если нечего добавить, нажмите «Пропустить»",
                         reply_markup=cancel_kb(texts.BTN_SKIP))


@router.message(BookingForm.comment, F.text)
async def got_comment(message: Message, state: FSMContext, catalog: Catalog, tz: ZoneInfo):
    comment = None if message.text == texts.BTN_SKIP else message.text.strip()[:500]
    await state.update_data(comment=comment, form_done=True)
    await state.set_state(BookingForm.confirm)
    await message.answer("Почти готово, проверьте:", reply_markup=main_menu())
    await _send_summary(message, state, catalog, tz)


@router.message(BookingForm.name)
@router.message(BookingForm.phone)
@router.message(BookingForm.comment)
async def form_not_text(message: Message):
    await message.answer("Ответьте текстом, пожалуйста. Или «Отмена», чтобы выйти")


# --- итог --------------------------------------------------------------------------------

def _summary_text(data: dict, catalog: Catalog, tz) -> str:
    service, master = _service(data, catalog), catalog.master(data.get("master", ""))
    lines = [
        "<b>Ваша запись</b>",
        f"📅 {fmt_dt(_start(data, tz))}",
        f"🏷 {escape(service.title)}",
        f"👤 Мастер: {escape(master.name)}",
        f"💰 {texts.price(service.price)}, {texts.duration(service.duration)}",
        f"Имя: {escape(data['name'])}",
        f"Телефон: {escape(data['phone'])}",
    ]
    if data.get("comment"):
        lines.append(f"Комментарий: {escape(data['comment'])}")
    return "\n".join(lines)


async def _send_summary(message: Message, state: FSMContext, catalog: Catalog, tz, edit: bool = False):
    text = _summary_text(await state.get_data(), catalog, tz)
    if edit:
        await message.edit_text(text, reply_markup=kb.summary_kb())
    else:
        await message.answer(text, reply_markup=kb.summary_kb())


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "ok"))
async def confirm_booking(callback: CallbackQuery, state: FSMContext, catalog: Catalog, tz: ZoneInfo):
    data = await state.get_data()
    if not all(k in data for k in ("svc", "master", "day", "time", "name", "phone")):
        return await callback.answer(STALE, show_alert=True)
    await state.clear()
    # пока что без базы, потом прикручу
    await _edit(callback, "Готово, вы записаны!\n\n" + _summary_text(data, catalog, tz))


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "edit"))
async def edit_summary(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=kb.edit_kb())
    await callback.answer("Что поменяем?")


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "show"))
async def back_to_summary(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=kb.summary_kb())
    await callback.answer()


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "time"))
async def edit_time(callback: CallbackQuery, state: FSMContext, catalog: Catalog, tz: ZoneInfo):
    await state.set_state(BookingForm.choosing)
    await _show_days(callback, state, catalog, tz)


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "form"))
async def edit_form(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer()
    await _ask_name(callback.message, state, callback.from_user.first_name)


@router.callback_query(SummaryCb.filter(F.action == "cancel"))
async def cancel_summary(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await _edit(callback, "Хорошо, не записываю. Если передумаете, нажмите «Записаться»")
