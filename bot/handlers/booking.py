import logging
from datetime import datetime
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.catalog import Catalog, Direction, Master, Service
from bot.config import Settings
from bot.handlers.common import is_admin
from bot.keyboards import booking as kb
from bot.keyboards.callbacks import BackCb, DayCb, DirCb, MasterCb, SummaryCb, SvcCb, TimeCb
from bot.keyboards.common import cancel_kb, main_menu, phone_kb
from bot.services import notify
from bot.services.booking import BookingService, SlotTaken
from bot.services.validation import normalize_phone, validate_name
from bot.timeutil import fmt_day, fmt_dt

log = logging.getLogger(__name__)
router = Router(name="booking")

STALE = "Кнопка устарела, нажмите «Записаться» ещё раз"


class BookingForm(StatesGroup):
    choosing = State()
    name = State()
    phone = State()
    comment = State()
    confirm = State()


def _ctx(data: dict, catalog: Catalog) -> tuple[Direction | None, Service | None, Master | None]:
    direction = catalog.direction(data.get("dir", ""))
    if not direction:
        return None, None, None
    return direction, direction.service(data.get("svc", "")), direction.master(data.get("master", ""))


def _day(data: dict):
    return datetime.strptime(data["day"], "%Y%m%d").date()


def _start(data: dict, tz) -> datetime:
    return datetime.strptime(data["day"] + data["time"], "%Y%m%d%H%M").replace(tzinfo=tz)


async def _edit(callback: CallbackQuery, text: str, markup=None) -> None:
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


# --- выбор направления, услуги, мастера --------------------------------------------------

@router.message(F.text == texts.BTN_BOOK)
@router.message(Command("book"))
async def start_booking(message: Message, state: FSMContext, catalog: Catalog):
    await state.clear()
    await state.set_state(BookingForm.choosing)
    if len(catalog.directions) == 1:
        direction = catalog.directions[0]
        await state.update_data(dir=direction.id)
        await message.answer("Выберите услугу:", reply_markup=kb.services_kb(direction, can_go_back=False))
    else:
        await message.answer("Куда записываемся?", reply_markup=kb.directions_kb(catalog))


@router.callback_query(DirCb.filter())
async def pick_direction(callback: CallbackQuery, callback_data: DirCb, state: FSMContext, catalog: Catalog):
    direction = catalog.direction(callback_data.id)
    if not direction:
        return await callback.answer(STALE, show_alert=True)
    await state.set_state(BookingForm.choosing)
    await state.update_data(dir=direction.id)
    await _edit(callback, f"<b>{escape(direction.title)}</b>\nВыберите услугу:",
                kb.services_kb(direction, can_go_back=len(catalog.directions) > 1))


@router.callback_query(SvcCb.filter())
async def pick_service(callback: CallbackQuery, callback_data: SvcCb, state: FSMContext, catalog: Catalog):
    direction, _, _ = _ctx(await state.get_data(), catalog)
    service = direction.service(callback_data.id) if direction else None
    if not service:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(svc=service.id)
    await _edit(callback, f"<b>{escape(service.title)}</b>, {texts.price(service.price)}\nК кому записать?",
                kb.masters_kb(direction))


@router.callback_query(MasterCb.filter())
async def pick_master(callback: CallbackQuery, callback_data: MasterCb, state: FSMContext,
                      catalog: Catalog, svc: BookingService):
    direction, service, _ = _ctx(await state.get_data(), catalog)
    master = direction.master(callback_data.id) if direction else None
    if not service or not master:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(master=master.id)
    await _show_days(callback, state, catalog, svc)


async def _show_days(callback: CallbackQuery, state: FSMContext, catalog: Catalog, svc: BookingService):
    _, service, master = _ctx(await state.get_data(), catalog)
    days = await svc.days_overview(service, master)
    await _edit(callback, f"{escape(service.title)} · мастер: {escape(master.name)}\n"
                          f"Выберите день (✖ выходной или всё занято):", kb.days_kb(days))


@router.callback_query(DayCb.filter())
async def pick_day(callback: CallbackQuery, callback_data: DayCb, state: FSMContext,
                   catalog: Catalog, svc: BookingService):
    if not _ctx(await state.get_data(), catalog)[2]:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(day=callback_data.d)
    await _show_times(callback, state, catalog, svc)


async def _show_times(callback: CallbackQuery, state: FSMContext, catalog: Catalog, svc: BookingService,
                      note: str = ""):
    data = await state.get_data()
    _, service, master = _ctx(data, catalog)
    day = _day(data)
    slots = await svc.day_slots(service, master, day)
    if not any(s.free for s in slots):
        note += "\nНа этот день свободного времени уже нет, выберите другой."
    text = (f"{note}\n" if note else "") + (
        f"{escape(service.title)} · {fmt_day(day)}\n"
        f"Мастер: {escape(master.name)}\n"
        f"Свободное время (✖ занято):")
    await _edit(callback, text.strip(), kb.times_kb(slots))


@router.callback_query(TimeCb.filter())
async def pick_time(callback: CallbackQuery, callback_data: TimeCb, state: FSMContext,
                    catalog: Catalog, svc: BookingService, settings: Settings):
    data = await state.get_data()
    _, service, master = _ctx(data, catalog)
    if not master or "day" not in data:
        return await callback.answer(STALE, show_alert=True)
    start = datetime.strptime(data["day"] + callback_data.t, "%Y%m%d%H%M").replace(tzinfo=svc.tz)
    slots = await svc.day_slots(service, master, start.date())
    if not any(s.start == start and s.free for s in slots):
        await callback.answer("Это время только что заняли, выберите другое", show_alert=True)
        return await _show_times(callback, state, catalog, svc)
    await state.update_data(time=callback_data.t)
    if data.get("form_done"):
        await state.set_state(BookingForm.confirm)
        await callback.answer()
        return await _send_summary(callback.message, state, catalog, svc, settings, edit=True)

    await callback.message.edit_text(f"{escape(service.title)}, {fmt_dt(start)}")
    await callback.answer()
    await _ask_name(callback.message, state, callback.from_user.first_name)


@router.callback_query(BackCb.filter())
async def go_back(callback: CallbackQuery, callback_data: BackCb, state: FSMContext,
                  catalog: Catalog, svc: BookingService):
    direction, service, master = _ctx(await state.get_data(), catalog)
    to = callback_data.to
    if to == "dirs":
        await state.set_state(BookingForm.choosing)
        return await _edit(callback, "Куда записываемся?", kb.directions_kb(catalog))
    if not direction:
        return await callback.answer(STALE, show_alert=True)
    if to == "services":
        return await _edit(callback, f"<b>{escape(direction.title)}</b>\nВыберите услугу:",
                           kb.services_kb(direction, can_go_back=len(catalog.directions) > 1))
    if not service:
        return await callback.answer(STALE, show_alert=True)
    if to == "masters":
        return await _edit(callback, f"<b>{escape(service.title)}</b>, {texts.price(service.price)}\n"
                                     f"К кому записать?", kb.masters_kb(direction))
    if to == "days" and master:
        await state.set_state(BookingForm.choosing)
        return await _show_days(callback, state, catalog, svc)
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
async def got_comment(message: Message, state: FSMContext, catalog: Catalog, svc: BookingService,
                      settings: Settings):
    comment = None if message.text == texts.BTN_SKIP else message.text.strip()[:500]
    await state.update_data(comment=comment, form_done=True)
    await state.set_state(BookingForm.confirm)
    await message.answer("Почти готово, проверьте:",
                         reply_markup=main_menu(is_admin(settings, message.from_user.id)))
    await _send_summary(message, state, catalog, svc, settings)


@router.message(BookingForm.name)
@router.message(BookingForm.phone)
@router.message(BookingForm.comment)
async def form_not_text(message: Message):
    await message.answer("Ответьте текстом, пожалуйста. Или «Отмена», чтобы выйти")


# --- итог и запись -----------------------------------------------------------------------

def _summary_text(data: dict, catalog: Catalog, tz) -> str:
    direction, service, master = _ctx(data, catalog)
    lines = [
        "<b>Ваша запись</b>",
        f"📅 {fmt_dt(_start(data, tz))}",
        f"🏷 {escape(direction.title)}: {escape(service.title)}",
        f"👤 Мастер: {escape(master.name)}",
        f"💰 {texts.price(service.price)}, {texts.duration(service.duration)}",
        f"Имя: {escape(data['name'])}",
        f"Телефон: {escape(data['phone'])}",
    ]
    if data.get("comment"):
        lines.append(f"Комментарий: {escape(data['comment'])}")
    return "\n".join(lines)


async def _send_summary(message: Message, state: FSMContext, catalog: Catalog, svc: BookingService,
                        settings: Settings, edit: bool = False):
    text = _summary_text(await state.get_data(), catalog, svc.tz)
    if edit:
        await message.edit_text(text, reply_markup=kb.summary_kb())
    else:
        await message.answer(text, reply_markup=kb.summary_kb())


def _ready(data: dict, catalog: Catalog) -> bool:
    return bool(_ctx(data, catalog)[2]) and all(k in data for k in ("svc", "day", "time", "name", "phone"))


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "ok"))
async def confirm_booking(callback: CallbackQuery, state: FSMContext, catalog: Catalog,
                          svc: BookingService, settings: Settings, bot: Bot):
    data = await state.get_data()
    if not _ready(data, catalog):
        return await callback.answer(STALE, show_alert=True)
    direction, service, master = _ctx(data, catalog)
    user = callback.from_user
    try:
        booking = await svc.book(user_id=user.id, username=user.username, direction=direction, service=service,
                                 master=master, start=_start(data, svc.tz),
                                 client_name=data["name"], phone=data["phone"], comment=data.get("comment"))
    except SlotTaken:
        await state.set_state(BookingForm.choosing)
        await callback.answer()
        return await _show_times(callback, state, catalog, svc,
                                 note="Пока вы заполняли анкету, это время успели занять. Выберите другое:")

    await state.clear()
    card = texts.booking_card(booking, catalog, svc.tz)
    await _edit(callback, f"Заявка отправлена!\n\n{card}\n\n"
                          f"Администратор подтвердит запись, и я сразу напишу. Время за вами уже закреплено")
    await notify.announce_booking(bot, svc, settings.admin_ids, booking)


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "edit"))
async def edit_summary(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=kb.edit_kb())
    await callback.answer("Что поменяем?")


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "show"))
async def back_to_summary(callback: CallbackQuery):
    await callback.message.edit_reply_markup(reply_markup=kb.summary_kb())
    await callback.answer()


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "time"))
async def edit_time(callback: CallbackQuery, state: FSMContext, catalog: Catalog, svc: BookingService):
    await state.set_state(BookingForm.choosing)
    await _show_days(callback, state, catalog, svc)


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "form"))
async def edit_form(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer()
    await _ask_name(callback.message, state, callback.from_user.first_name)


@router.callback_query(SummaryCb.filter(F.action == "cancel"))
async def cancel_summary(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await _edit(callback, "Хорошо, не записываю. Если передумаете, нажмите «Записаться»")
