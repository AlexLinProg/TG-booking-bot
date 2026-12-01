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
from bot.keyboards.callbacks import BackCb, DayCb, MasterCb, SvcCb, TimeCb
from bot.services.slots import booking_days, master_day_slots
from bot.timeutil import fmt_day, fmt_dt

router = Router(name="booking")

STALE = "Кнопка устарела, нажмите «Записаться» ещё раз"


class BookingForm(StatesGroup):
    choosing = State()


def _service(data: dict, catalog: Catalog) -> Service | None:
    return catalog.service(data.get("svc", ""))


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
    # анкету добавлю следующим шагом
    await _edit(callback, f"{escape(service.title)}, {fmt_dt(start)}. Записал (пока что только на словах)")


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
