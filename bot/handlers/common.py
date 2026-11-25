from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from bot.keyboards.common import main_menu

router = Router(name="common")


@router.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer("Здравствуйте! Это бот записи. Выберите, что нужно:", reply_markup=main_menu())
