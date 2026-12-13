import logging
from datetime import datetime
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.catalog import Catalog, Direction, FormField, Service
from bot.config import Settings
from bot.db import Status
from bot.handlers.common import is_admin, reset_flow
from bot.keyboards import booking as kb
from bot.keyboards.callbacks import BackCb, DayCb, DirCb, MasterCb, SummaryCb, SvcCb, TimeCb
from bot.keyboards.common import cancel_kb, main_menu, phone_kb
from bot.services import notify
from bot.services.booking import BookingError, BookingService, SlotTaken, TooLate
from bot.services.payments import get_provider
from bot.services.validation import normalize_phone, validate_field, validate_name
from bot.timeutil import fmt_day, fmt_dt

log = logging.getLogger(__name__)
router = Router(name="booking")

STALE = "Кнопка устарела, нажмите «Записаться» ещё раз"


class BookingForm(StatesGroup):
    choosing = State()
    name = State()
    phone = State()
    extra = State()
    comment = State()
    confirm = State()


def _ctx(data: dict, catalog: Catalog) -> tuple[Direction | None, Service | None]:
    direction = catalog.direction(data.get("dir", ""))
    service = direction.service(data.get("svc", "")) if direction else None
    return direction, service


def _day(data: dict):
    return datetime.strptime(data["day"], "%Y%m%d").date()


def _start(data: dict, tz) -> datetime:
    return datetime.strptime(data["day"] + data["time"], "%Y%m%d%H%M").replace(tzinfo=tz)


def _master_name(direction: Direction, master_id: str | None) -> str:
    m = direction.master(master_id) if master_id else None
    return m.name if m else "любой свободный"


async def _edit(callback: CallbackQuery, text: str, markup=None) -> None:
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


# --- выбор направления, услуги, мастера --------------------------------------------------

@router.message(F.text == texts.BTN_BOOK)
@router.message(Command("book"))
async def start_booking(message: Message, state: FSMContext, catalog: Catalog):
    await reset_flow(state)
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
    direction, _ = _ctx(await state.get_data(), catalog)
    service = direction.service(callback_data.id) if direction else None
    if not service:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(svc=service.id)
    await _edit(callback, f"<b>{escape(service.title)}</b>, {texts.price(service.price)}\nК кому записать?",
                kb.masters_kb(direction))


@router.callback_query(MasterCb.filter())
async def pick_master(callback: CallbackQuery, callback_data: MasterCb, state: FSMContext,
                      catalog: Catalog, svc: BookingService):
    direction, service = _ctx(await state.get_data(), catalog)
    if not service:
        return await callback.answer(STALE, show_alert=True)
    master_id = None if callback_data.id == "any" else callback_data.id
    if master_id and not direction.master(master_id):
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(master=master_id)
    await show_days(callback, state, catalog, svc)


async def show_days(callback: CallbackQuery, state: FSMContext, catalog: Catalog, svc: BookingService):
    data = await state.get_data()
    direction, service = _ctx(data, catalog)
    days = await svc.days_overview(direction, service, data.get("master"), exclude_booking=data.get("reschedule"))
    back_to = "my" if data.get("reschedule") else "masters"
    head = "Перенос записи. " if data.get("reschedule") else ""
    await _edit(callback,
                f"{head}{escape(service.title)} · мастер: {escape(_master_name(direction, data.get('master')))}\n"
                f"Выберите день (✖ выходной или всё занято):",
                kb.days_kb(days, back_to))


@router.callback_query(DayCb.filter())
async def pick_day(callback: CallbackQuery, callback_data: DayCb, state: FSMContext,
                   catalog: Catalog, svc: BookingService):
    if not _ctx(await state.get_data(), catalog)[1]:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(day=callback_data.d)
    await _show_times(callback, state, catalog, svc)


async def _show_times(callback: CallbackQuery, state: FSMContext, catalog: Catalog, svc: BookingService,
                      note: str = ""):
    data = await state.get_data()
    direction, service = _ctx(data, catalog)
    day = _day(data)
    slots = await svc.day_slots(direction, service, data.get("master"), day, exclude_booking=data.get("reschedule"))
    if not any(s.free for s in slots):
        note += "\nНа этот день свободного времени уже нет, выберите другой."
    text = (f"{note}\n" if note else "") + (
        f"{escape(service.title)} · {fmt_day(day)}\n"
        f"Мастер: {escape(_master_name(direction, data.get('master')))}\n"
        f"Свободное время (✖ занято):")
    await _edit(callback, text.strip(), kb.times_kb(slots))


@router.callback_query(TimeCb.filter())
async def pick_time(callback: CallbackQuery, callback_data: TimeCb, state: FSMContext,
                    catalog: Catalog, svc: BookingService, settings: Settings):
    data = await state.get_data()
    direction, service = _ctx(data, catalog)
    if not service or "day" not in data:
        return await callback.answer(STALE, show_alert=True)
    start = datetime.strptime(data["day"] + callback_data.t, "%Y%m%d%H%M").replace(tzinfo=svc.tz)
    slots = await svc.day_slots(direction, service, data.get("master"), start.date(),
                                exclude_booking=data.get("reschedule"))
    if not any(s.start == start and s.free for s in slots):
        await callback.answer("Это время только что заняли, выберите другое", show_alert=True)
        return await _show_times(callback, state, catalog, svc)
    await state.update_data(time=callback_data.t)

    if data.get("reschedule"):
        await state.set_state(BookingForm.confirm)
        return await _edit(callback, f"Перенести запись на {fmt_dt(start)}?", kb.move_confirm_kb())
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
    data = await state.get_data()
    direction, service = _ctx(data, catalog)
    to = callback_data.to
    if to == "dirs":
        await state.set_state(BookingForm.choosing)
        return await _edit(callback, "Куда записываемся?", kb.directions_kb(catalog))
    if not direction:
        return await callback.answer(STALE, show_alert=True)
    if to == "services":
        return await _edit(callback, f"<b>{escape(direction.title)}</b>\nВыберите услугу:",
                           kb.services_kb(direction, can_go_back=len(catalog.directions) > 1))
    if to == "my":
        from bot.handlers.my import show_booking
        return await show_booking(callback, data.get("reschedule", 0), state, svc)
    if not service:
        return await callback.answer(STALE, show_alert=True)
    if to == "masters":
        return await _edit(callback, f"<b>{escape(service.title)}</b>, {texts.price(service.price)}\n"
                                     f"К кому записать?", kb.masters_kb(direction))
    if to == "days":
        await state.set_state(BookingForm.choosing)
        return await show_days(callback, state, catalog, svc)
    await callback.answer()


# --- анкета ------------------------------------------------------------------------------

async def _ask_name(message: Message, state: FSMContext, suggestion: str | None):
    await state.set_state(BookingForm.name)
    await state.update_data(extra={}, extra_idx=0, form_done=False)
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
async def got_contact(message: Message, state: FSMContext, catalog: Catalog):
    raw = message.contact.phone_number
    phone = normalize_phone(raw if raw.startswith("+") else "+" + raw)
    if not phone:
        return await message.answer("Не смог разобрать номер из контакта, напишите его вручную")
    await _phone_ok(message, state, catalog, phone)


@router.message(BookingForm.phone, F.text)
async def got_phone_text(message: Message, state: FSMContext, catalog: Catalog):
    phone = normalize_phone(message.text)
    if not phone:
        return await message.answer("Не похоже на номер телефона. Пример: +7 (XXX) XXX-XX-XX или 8XXXXXXXXXX")
    await _phone_ok(message, state, catalog, phone)


async def _phone_ok(message: Message, state: FSMContext, catalog: Catalog, phone: str):
    await state.update_data(phone=phone)
    await _next_extra(message, state, catalog)


def _fields(data: dict, catalog: Catalog) -> list[FormField]:
    direction, service = _ctx(data, catalog)
    return direction.form_for(service) if service else []


async def _next_extra(message: Message, state: FSMContext, catalog: Catalog):
    data = await state.get_data()
    fields = _fields(data, catalog)
    idx = data.get("extra_idx", 0)
    if idx >= len(fields):
        await state.set_state(BookingForm.comment)
        return await message.answer("Комментарий для мастера? Если нечего добавить, нажмите «Пропустить»",
                                    reply_markup=cancel_kb(texts.BTN_SKIP))
    field = fields[idx]
    await state.set_state(BookingForm.extra)
    text = field.label + (f"\n<i>{escape(field.hint)}</i>" if field.hint else "")
    await message.answer(text, reply_markup=cancel_kb(None if field.required else texts.BTN_SKIP))


@router.message(BookingForm.extra, F.text)
async def got_extra(message: Message, state: FSMContext, catalog: Catalog):
    data = await state.get_data()
    fields = _fields(data, catalog)
    idx = data.get("extra_idx", 0)
    if idx >= len(fields):
        return await _next_extra(message, state, catalog)
    field = fields[idx]
    raw = "" if (message.text == texts.BTN_SKIP and not field.required) else message.text
    value, error = validate_field(field, raw)
    if error:
        return await message.answer(error)
    extra = dict(data.get("extra") or {})
    if value is not None:
        extra[field.key] = value
    await state.update_data(extra=extra, extra_idx=idx + 1)
    await _next_extra(message, state, catalog)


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
@router.message(BookingForm.extra)
@router.message(BookingForm.comment)
async def form_not_text(message: Message):
    await message.answer("Ответьте текстом, пожалуйста. Или «Отмена», чтобы выйти")


# --- итог и запись -----------------------------------------------------------------------

def _summary_text(data: dict, catalog: Catalog, tz) -> str:
    direction, service = _ctx(data, catalog)
    lines = [
        "<b>Ваша запись</b>",
        f"📅 {fmt_dt(_start(data, tz))}",
        f"🏷 {escape(direction.title)}: {escape(service.title)}",
        f"👤 Мастер: {escape(_master_name(direction, data.get('master')))}",
        f"💰 {texts.price(service.price)}, {texts.duration(service.duration)}",
        f"Имя: {escape(data['name'])}",
        f"Телефон: {escape(data['phone'])}",
    ]
    labels = {f.key: f.label for f in direction.form_for(service)}
    for key, value in (data.get("extra") or {}).items():
        lines.append(f"{escape(labels.get(key, key))}: {escape(value)}")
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
    return bool(_ctx(data, catalog)[1]) and all(k in data for k in ("day", "time", "name", "phone"))


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "ok"))
async def confirm_booking(callback: CallbackQuery, state: FSMContext, catalog: Catalog,
                          svc: BookingService, settings: Settings, bot: Bot):
    data = await state.get_data()
    if not _ready(data, catalog):
        return await callback.answer(STALE, show_alert=True)
    direction, service = _ctx(data, catalog)
    user = callback.from_user
    try:
        booking = await svc.book(user_id=user.id, username=user.username, direction=direction, service=service,
                                 master_id=data.get("master"), start=_start(data, svc.tz),
                                 client_name=data["name"], phone=data["phone"],
                                 comment=data.get("comment"), extra=data.get("extra"))
    except SlotTaken:
        await state.set_state(BookingForm.choosing)
        await callback.answer()
        return await _show_times(callback, state, catalog, svc,
                                 note="Пока вы заполняли анкету, это время успели занять. Выберите другое:")
    except BookingError as e:
        log.warning("запись не создалась: %s", e)
        return await callback.answer("Не получилось записать, попробуйте выбрать время заново", show_alert=True)

    await reset_flow(state)
    card = texts.booking_card(booking, catalog, svc.tz)
    if booking.status == Status.CONFIRMED:
        await _edit(callback, f"Готово, вы записаны!\n\n{card}\n\nНапомню за сутки и за 2 часа")
    else:
        await _edit(callback, f"Заявка отправлена!\n\n{card}\n\n"
                              f"Администратор подтвердит запись, и я сразу напишу. Время за вами уже закреплено")
    await notify.announce_booking(bot, svc, settings.admin_ids, booking)

    provider = get_provider(settings.payments_enabled)
    if provider:
        # место под онлайн-оплату, сейчас PAYMENTS_ENABLED=false и сюда не заходим
        try:
            invoice = await provider.create_invoice(booking.id, booking.price, service.title)
            await callback.message.answer(f"Оплатить онлайн: {invoice.url}")
        except NotImplementedError:
            log.warning("оплата включена, но не подключена, запись %s без оплаты", booking.id)


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "move"))
async def confirm_move(callback: CallbackQuery, state: FSMContext, catalog: Catalog,
                       svc: BookingService, settings: Settings, bot: Bot):
    data = await state.get_data()
    if not data.get("reschedule") or "time" not in data:
        return await callback.answer(STALE, show_alert=True)
    try:
        booking = await svc.reschedule(data["reschedule"], callback.from_user.id, _start(data, svc.tz))
    except TooLate:
        await reset_flow(state)
        return await _edit(callback, f"До записи осталось меньше {catalog.rules.change_hours} ч, "
                                     f"перенести через бота уже нельзя. Позвоните нам, пожалуйста")
    except SlotTaken:
        await state.set_state(BookingForm.choosing)
        await callback.answer()
        return await _show_times(callback, state, catalog, svc, note="Это время успели занять, выберите другое:")
    except BookingError:
        await reset_flow(state)
        return await _edit(callback, "Запись не найдена, возможно её уже отменили")

    await reset_flow(state)
    card = texts.booking_card(booking, catalog, svc.tz)
    tail = "" if booking.status == Status.CONFIRMED else "\n\nНовое время ждёт подтверждения администратора"
    await _edit(callback, f"Перенёс!\n\n{card}{tail}")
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
    await show_days(callback, state, catalog, svc)


@router.callback_query(BookingForm.confirm, SummaryCb.filter(F.action == "form"))
async def edit_form(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer()
    await _ask_name(callback.message, state, callback.from_user.first_name)


@router.callback_query(SummaryCb.filter(F.action == "cancel"))
async def cancel_summary(callback: CallbackQuery, state: FSMContext):
    await reset_flow(state)
    await _edit(callback, "Хорошо, не записываю. Если передумаете, нажмите «Записаться»")
