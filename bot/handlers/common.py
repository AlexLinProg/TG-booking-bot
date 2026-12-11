from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.catalog import Catalog
from bot.config import Settings
from bot.keyboards.callbacks import NOOP
from bot.keyboards.common import main_menu

router = Router(name="common")

# ключи состояния, которые переживают сброс сценария (фильтр реестра у админа)
KEEP_KEYS = ("f_dir", "f_master")


async def reset_flow(state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    keep = {k: data[k] for k in KEEP_KEYS if k in data}
    if keep:
        await state.set_data(keep)


def is_admin(settings: Settings, user_id: int) -> bool:
    return user_id in settings.admin_ids


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, catalog: Catalog, settings: Settings):
    await reset_flow(state)
    await message.answer(
        f"Здравствуйте! Это бот записи «{catalog.business_name}».\n"
        "Здесь можно выбрать услугу, мастера и свободное время, посмотреть цены и контакты.",
        reply_markup=main_menu(is_admin(settings, message.from_user.id)))


@router.message(StateFilter("*"), F.text == texts.BTN_CANCEL)
@router.message(StateFilter("*"), Command("cancel"))
async def cancel_any(message: Message, state: FSMContext, settings: Settings):
    await reset_flow(state)
    await message.answer("Хорошо, отменил. Если что, я тут)",
                         reply_markup=main_menu(is_admin(settings, message.from_user.id)))


@router.message(F.text == texts.BTN_PRICES)
@router.message(Command("prices"))
async def show_prices(message: Message, catalog: Catalog):
    await message.answer("<b>Цены</b>\n\n" + texts.prices_text(catalog))


@router.message(F.text == texts.BTN_ABOUT)
@router.message(Command("about"))
async def show_about(message: Message, catalog: Catalog):
    parts = [texts.about_text(d) for d in catalog.directions]
    await message.answer("\n\n".join(parts), disable_web_page_preview=True)


@router.callback_query(F.data == NOOP)
async def noop(callback: CallbackQuery):
    await callback.answer("Это время недоступно, выберите другое")
