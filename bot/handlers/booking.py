from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.catalog import Catalog, Service
from bot.keyboards import booking as kb
from bot.keyboards.callbacks import BackCb, MasterCb, SvcCb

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
async def pick_master(callback: CallbackQuery, callback_data: MasterCb, state: FSMContext, catalog: Catalog):
    service = _service(await state.get_data(), catalog)
    master = catalog.master(callback_data.id)
    if not service or not master:
        return await callback.answer(STALE, show_alert=True)
    await state.update_data(master=master.id)
    # дальше будет выбор дня и времени
    await _edit(callback, f"{escape(service.title)} у мастера {escape(master.name)}. Скоро тут будет выбор времени")


@router.callback_query(BackCb.filter())
async def go_back(callback: CallbackQuery, callback_data: BackCb, catalog: Catalog):
    if callback_data.to == "services":
        return await _edit(callback, "Выберите услугу:", kb.services_kb(catalog))
    await callback.answer()
