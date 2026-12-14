"""Прогон сценариев через диспетчер без Telegram: запросы бота перехватываются фейковой сессией."""
from datetime import datetime
from itertools import count

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, EditMessageText, SendDocument, SendMessage
from aiogram.types import CallbackQuery, Chat, Contact, Message, Update, User

from bot.app import build_dispatcher
from bot.config import Settings
from bot.db import Status
from tests.conftest import PHONE

ADMINS = (100, 200)
CLIENT = 1


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.ids = count(1000)

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, (SendMessage, SendDocument)):
            return Message(message_id=next(self.ids), date=datetime.now(),
                           chat=Chat(id=method.chat_id, type="private"), text=getattr(method, "text", None))
        if isinstance(method, (AnswerCallbackQuery, EditMessageText, EditMessageReplyMarkup)):
            return True
        raise AssertionError(f"неожиданный запрос {type(method).__name__}")

    async def close(self):
        pass

    async def stream_content(self, *a, **kw):  # pragma: no cover
        yield b""

    def sent(self, chat_id=None, kind=SendMessage):
        return [c for c in self.calls if isinstance(c, kind) and (chat_id is None or c.chat_id == chat_id)]

    def last_markup(self):
        for c in reversed(self.calls):
            markup = getattr(c, "reply_markup", None)
            if markup is not None and hasattr(markup, "inline_keyboard"):
                return markup
        raise AssertionError("нет инлайн-клавиатуры")


class Harness:
    def __init__(self, svc, catalog):
        self.session = FakeSession()
        self.bot = Bot("123:abc", session=self.session)
        settings = Settings(_env_file=None, bot_token="123:abc", ADMIN_IDS=",".join(map(str, ADMINS)))
        self.dp = build_dispatcher(settings, catalog, svc)
        self.uid = count(1)

    def user(self, uid):
        return User(id=uid, is_bot=False, first_name="Иван", username=f"user{uid}")

    async def text(self, uid, text=None, contact=None):
        msg = Message(message_id=next(self.uid), date=datetime.now(), chat=Chat(id=uid, type="private"),
                      from_user=self.user(uid), text=text, contact=contact)
        await self.dp.feed_update(self.bot, Update(update_id=next(self.uid), message=msg))

    async def press(self, uid, data, message_id=1):
        msg = Message(message_id=message_id, date=datetime.now(), chat=Chat(id=uid, type="private"), text="x")
        cb = CallbackQuery(id=str(next(self.uid)), from_user=self.user(uid), chat_instance="c", data=data,
                           message=msg)
        await self.dp.feed_update(self.bot, Update(update_id=next(self.uid), callback_query=cb))

    def button(self, text_part):
        for row in self.session.last_markup().inline_keyboard:
            for b in row:
                if text_part in b.text:
                    return b.callback_data
        raise AssertionError(f"нет кнопки '{text_part}'")

    def buttons(self):
        return [b.text for row in self.session.last_markup().inline_keyboard for b in row]


@pytest.fixture
async def h(svc, catalog):
    harness = Harness(svc, catalog)
    yield harness
    await harness.bot.session.close()


async def book_haircut(h, uid=CLIENT, time_label="14:00"):
    await h.text(uid, "Записаться")
    await h.press(uid, h.button("Барбершоп"))
    await h.press(uid, h.button("Стрижка"))
    await h.press(uid, h.button("Борис"))
    await h.press(uid, h.button("Пн 07.01"))
    await h.press(uid, h.button(time_label))
    await h.text(uid, "Иван")
    await h.text(uid, "8 " + PHONE[2:])
    await h.text(uid, "Пропустить")
    await h.press(uid, h.button("Записаться"))


async def test_full_booking_and_confirm(h, svc):
    await book_haircut(h)
    [booking] = await svc.pending()
    assert booking.phone == PHONE and booking.master_id == "b"
    # оба админа получили карточку с кнопками
    admin_msgs = [m for a in ADMINS for m in h.session.sent(a)]
    assert len(admin_msgs) == 2 and all(m.reply_markup for m in admin_msgs)

    await h.press(100, f"dec:ok:{booking.id}")
    assert (await svc.get(booking.id)).status == Status.CONFIRMED
    assert "подтверждена" in h.session.sent(CLIENT)[-1].text
    edits = [c for c in h.session.calls if isinstance(c, EditMessageText) and "Подтвердил" in c.text]
    assert len(edits) == 2  # у обоих админов

    # второй админ опоздал
    before = len(h.session.sent(CLIENT))
    await h.press(200, f"dec:no:{booking.id}")
    assert (await svc.get(booking.id)).status == Status.CONFIRMED
    assert len(h.session.sent(CLIENT)) == before
    alert = [c for c in h.session.calls if isinstance(c, AnswerCallbackQuery)][-1]
    assert alert.show_alert and "Уже обработано" in alert.text


async def test_busy_time_not_pressable(h, svc):
    await book_haircut(h)
    await h.text(2, "Записаться")
    await h.press(2, h.button("Барбершоп"))
    await h.press(2, h.button("Стрижка"))
    await h.press(2, h.button("Борис"))
    await h.press(2, h.button("Пн 07.01"))
    assert "✖ 14:00" in h.buttons()
    assert h.button("✖ 14:00") == "noop"


async def test_bad_phone_then_contact_and_extra_fields(h, svc):
    await h.text(CLIENT, "Записаться")
    await h.press(CLIENT, h.button("Автосервис"))
    await h.press(CLIENT, h.button("Масло"))
    await h.press(CLIENT, h.button("Любой"))
    await h.press(CLIENT, h.button("Пн 07.01"))
    await h.press(CLIENT, h.button("10:00"))
    await h.text(CLIENT, "Иван")
    await h.text(CLIENT, "12345")
    assert "Не похоже" in h.session.sent(CLIENT)[-1].text
    contact = Contact(phone_number="79990001122", first_name="Иван", user_id=CLIENT)
    await h.text(CLIENT, contact=contact)
    await h.text(CLIENT, "Kia Rio")
    await h.text(CLIENT, "16")
    assert "2016" in h.session.sent(CLIENT)[-1].text  # подсказка из конфига
    await h.text(CLIENT, "2016")
    await h.text(CLIENT, "Пропустить")  # необязательное поле услуги
    await h.text(CLIENT, "Пропустить")  # комментарий
    await h.press(CLIENT, h.button("Записаться"))
    [b] = await svc.user_upcoming(CLIENT)
    assert b.status == Status.CONFIRMED  # auto_confirm в тестовом конфиге
    assert b.extra == {"car": "Kia Rio", "year": "2016"} and b.phone == "+" + contact.phone_number
    # без кнопок у админов, подтверждать нечего
    assert all(m.reply_markup is None for a in ADMINS for m in h.session.sent(a))


async def test_my_bookings_cancel_and_move(h, svc):
    await book_haircut(h)
    [b] = await svc.user_upcoming(CLIENT)
    await h.text(CLIENT, "Мои записи")
    await h.press(CLIENT, h.button("07.01 14:00"))
    await h.press(CLIENT, h.button("Перенести"))
    await h.press(CLIENT, h.button("Пн 07.01"))
    await h.press(CLIENT, h.button("16:00"))
    await h.press(CLIENT, h.button("Перенести"))
    moved = await svc.get(b.id)
    assert moved.moved_from is not None and moved.status == Status.PENDING
    assert any("Перенос записи" in m.text for m in h.session.sent(100))

    await h.press(CLIENT, f"my:open:{b.id}")
    await h.press(CLIENT, h.button("Отменить"))
    await h.press(CLIENT, h.button("Да, отменить"))
    assert (await svc.get(b.id)).status == Status.CANCELLED
    assert any("отменил" in m.text for m in h.session.sent(200))


async def test_admin_registry_close_and_export(h, svc):
    await book_haircut(h)
    await h.text(100, "Админка")
    await h.press(100, "adm:today")
    assert any(isinstance(c, EditMessageText) and "Стрижка" in c.text for c in h.session.calls)
    await h.press(100, "adm:filter")
    await h.press(100, h.button("Барбершоп"))
    await h.press(100, h.button("Артём"))
    await h.press(100, "adm:today")
    assert "Записей нет" in [c for c in h.session.calls if isinstance(c, EditMessageText)][-1].text

    await h.press(100, "cls:b:20300107:1700")
    assert (await svc.master_grid(svc.catalog.find_master("b")[1], datetime(2030, 1, 7).date()))[10][1] == "closed"

    await h.press(100, "exp:week")
    assert h.session.sent(100, SendDocument)
    await h.press(100, "exp:custom")
    await h.text(100, "01.01.2030-31.01.2030")
    assert len(h.session.sent(100, SendDocument)) == 2


async def test_not_admin_has_no_admin_panel(h):
    await h.text(CLIENT, "/admin")
    assert "Не совсем понял" in h.session.sent(CLIENT)[-1].text
