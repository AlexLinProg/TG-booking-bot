from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from bot import texts
from bot.keyboards.common import main_menu

router = Router(name="common")

# TODO: потом вынести в конфиг
PRICES = """<b>Цены</b>

• Мужская стрижка - 1500 ₽
• Оформление бороды - 900 ₽
• Стрижка + борода - 2200 ₽"""

ABOUT = """<b>Барбершоп</b>
📍 ул. Примерная, 12
📞 +7 900 000-00-01"""


@router.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer("Здравствуйте! Это бот записи. Выберите, что нужно:", reply_markup=main_menu())


@router.message(F.text == texts.BTN_PRICES)
async def show_prices(message: Message):
    await message.answer(PRICES)


@router.message(F.text == texts.BTN_ABOUT)
async def show_about(message: Message):
    await message.answer(ABOUT)
