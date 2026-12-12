import re
from datetime import date, datetime, timedelta
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, Filter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message, TelegramObject

from bot import texts
from bot.catalog import Catalog
from bot.config import Settings
from bot.db import ACTIVE, Booking
from bot.keyboards import admin as kb
from bot.keyboards.callbacks import AdminCb, CloseCb, DecisionCb, ExportCb, FilterCb
from bot.services import notify
from bot.services.booking import BookingError, BookingService
from bot.services.export import build_xlsx
from bot.services.slots import booking_days
from bot.timeutil import fmt_day, from_db

router = Router(name="admin")
MAX_LINES = 40


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject, settings: Settings) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and user.id in settings.admin_ids


router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class AdminForm(StatesGroup):
    export_period = State()


async def _filter(state: FSMContext) -> tuple[str | None, str | None]:
    data = await state.get_data()
    return data.get("f_dir") or None, data.get("f_master") or None


def _filter_label(catalog: Catalog, dir_id: str | None, master_id: str | None) -> str:
    if not dir_id:
        return "все"
    direction = catalog.direction(dir_id)
    if not direction:
        return "все"
    master = direction.master(master_id) if master_id else None
    return direction.title + (f" / {master.name}" if master else "")


async def _menu(state: FSMContext, catalog: Catalog) -> tuple[str, object]:
    dir_id, master_id = await _filter(state)
    return "<b>Админка</b>\nЧто смотрим?", kb.admin_menu_kb(_filter_label(catalog, dir_id, master_id))


@router.message(F.text == texts.BTN_ADMIN)
@router.message(Command("admin"))
async def admin_menu(message: Message, state: FSMContext, catalog: Catalog):
    text, markup = await _menu(state, catalog)
    await message.answer(text, reply_markup=markup)


@router.callback_query(AdminCb.filter(F.view == "menu"))
async def admin_menu_cb(callback: CallbackQuery, state: FSMContext, catalog: Catalog):
    await state.set_state(None)
    text, markup = await _menu(state, catalog)
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


# --- реестр ------------------------------------------------------------------------------

def _line(b: Booking, catalog: Catalog, tz) -> str:
    direction = catalog.direction(b.direction_id)
    service = direction.service(b.service_id) if direction else None
    master = direction.master(b.master_id) if direction else None
    icon = texts.STATUS_ICONS.get(b.status, "")
    return (f"{icon} {from_db(b.start_at, tz):%H:%M} {escape(service.title if service else b.service_id)}"
            f" · {escape(master.name if master else b.master_id)}"
            f" · {escape(b.client_name)} {escape(b.phone)} (№{b.id})")


def registry_text(bookings: list[Booking], catalog: Catalog, tz, title: str) -> str:
    if not bookings:
        return f"<b>{title}</b>\nЗаписей нет"
    lines, current_day = [f"<b>{title}</b>: {len(bookings)}"], None
    for b in bookings[:MAX_LINES]:
        day = from_db(b.start_at, tz).date()
        if day != current_day:
            lines.append(f"\n<b>{fmt_day(day)}</b>")
            current_day = day
        lines.append(_line(b, catalog, tz))
    if len(bookings) > MAX_LINES:
        lines.append(f"\n...и ещё {len(bookings) - MAX_LINES}, полный список в выгрузке Excel")
    return "\n".join(lines)


@router.callback_query(AdminCb.filter(F.view.in_({"today", "tomorrow", "week"})))
async def admin_registry(callback: CallbackQuery, callback_data: AdminCb, state: FSMContext,
                         catalog: Catalog, svc: BookingService):
    today_start, _ = svc.day_range(svc.now().date())
    ranges = {
        "today": ("Сегодня", today_start, today_start + timedelta(days=1)),
        "tomorrow": ("Завтра", today_start + timedelta(days=1), today_start + timedelta(days=2)),
        "week": ("Ближайшие 7 дней", today_start, today_start + timedelta(days=7)),
    }
    title, start, end = ranges[callback_data.view]
    dir_id, master_id = await _filter(state)
    bookings = await svc.list_bookings(start, end, dir_id, master_id, ACTIVE)
    label = _filter_label(catalog, dir_id, master_id)
    if label != "все":
        title += f" ({escape(label)})"
    await callback.message.edit_text(registry_text(bookings, catalog, svc.tz, title),
                                     reply_markup=kb.back_to_menu_kb())
    await callback.answer()


@router.callback_query(AdminCb.filter(F.view == "pending"))
async def admin_pending(callback: CallbackQuery, state: FSMContext, catalog: Catalog, svc: BookingService):
    dir_id, master_id = await _filter(state)
    bookings = await svc.pending(dir_id, master_id)
    if not bookings:
        return await callback.answer("Ожидающих подтверждения нет", show_alert=True)
    await callback.answer()
    shown = bookings[:10]
    for b in shown:
        msg = await callback.message.answer(texts.booking_card(b, catalog, svc.tz, for_admin=True),
                                            reply_markup=kb.decision_kb(b.id))
        await svc.save_admin_message(b.id, msg.chat.id, msg.message_id)
    if len(bookings) > len(shown):
        await callback.message.answer(f"Показал {len(shown)} из {len(bookings)}, остальные после этих")


@router.callback_query(DecisionCb.filter())
async def admin_decision(callback: CallbackQuery, callback_data: DecisionCb, svc: BookingService, bot: Bot):
    confirm = callback_data.action == "ok"
    admin = callback.from_user
    try:
        booking, changed = await svc.decide(callback_data.id, admin.id, admin.full_name, confirm)
    except BookingError:
        return await callback.answer("Запись не найдена", show_alert=True)

    if not changed:
        who = f" ({booking.decided_by_name})" if booking.decided_by_name else ""
        await callback.answer(f"Уже обработано: {texts.STATUS_TITLES.get(booking.status)}{who}", show_alert=True)
    else:
        await callback.answer("Подтверждено" if confirm else "Отклонено")
        card = texts.booking_card(booking, svc.catalog, svc.tz)
        if confirm:
            text = f"Ваша запись подтверждена ✅\n\n{card}\n\nНапомню за сутки и за 2 часа"
        else:
            direction = svc.catalog.direction(booking.direction_id)
            phone = f" или позвоните: {escape(direction.phone)}" if direction and direction.phone else ""
            text = (f"К сожалению, на это время записать не получится ❌\n\n{card}\n\n"
                    f"Выберите другое время через «Записаться»{phone}")
        await notify.send_safe(bot, booking.user_id, text)
    # обновляем карточку у всех админов, чтобы было видно, кто и что нажал
    await notify.refresh_admin_messages(bot, svc, booking)


# --- фильтр ------------------------------------------------------------------------------

@router.callback_query(AdminCb.filter(F.view == "filter"))
async def admin_filter(callback: CallbackQuery, catalog: Catalog):
    await callback.message.edit_text("Фильтр реестра: какое направление?", reply_markup=kb.filter_dirs_kb(catalog))
    await callback.answer()


@router.callback_query(FilterCb.filter())
async def admin_filter_pick(callback: CallbackQuery, callback_data: FilterCb, state: FSMContext, catalog: Catalog):
    direction = catalog.direction(callback_data.dir) if callback_data.dir else None
    if not callback_data.done and direction:
        await callback.message.edit_text(f"{escape(direction.title)}: какой мастер?",
                                         reply_markup=kb.filter_masters_kb(direction))
        return await callback.answer()
    await state.update_data(f_dir=direction.id if direction else None,
                            f_master=callback_data.master or None)
    text, markup = await _menu(state, catalog)
    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer("Фильтр применён")


# --- закрыть / открыть время -------------------------------------------------------------

async def _render_grid(callback: CallbackQuery, svc: BookingService, master_id: str, day: date):
    direction, master = svc.catalog.find_master(master_id)
    grid = await svc.master_grid(master, day)
    text = (f"<b>{escape(master.name)}</b> ({escape(direction.title)}), {fmt_day(day)}\n"
            f"Нажмите на время, чтобы закрыть или открыть. 🔒 закрыто, 📌 есть запись")
    if not grid:
        text += "\nПо графику выходной"
    await callback.message.edit_text(text, reply_markup=kb.close_grid_kb(master_id, day, grid))


@router.callback_query(AdminCb.filter(F.view == "close"))
async def admin_close(callback: CallbackQuery, catalog: Catalog):
    await callback.message.edit_text("У кого закрываем или открываем время?",
                                     reply_markup=kb.close_masters_kb(catalog))
    await callback.answer()


@router.callback_query(CloseCb.filter())
async def admin_close_pick(callback: CallbackQuery, callback_data: CloseCb, svc: BookingService):
    _, master = svc.catalog.find_master(callback_data.master)
    if not master:
        return await callback.answer("Мастер не найден", show_alert=True)
    if not callback_data.d:
        days = [(d, master.hours(d.weekday()) is not None)
                for d in booking_days(svc.now().date(), svc.catalog.rules.days_ahead)]
        await callback.message.edit_text(f"<b>{escape(master.name)}</b>: выберите день",
                                         reply_markup=kb.close_days_kb(master.id, days))
        return await callback.answer()

    day = datetime.strptime(callback_data.d, "%Y%m%d").date()
    t = callback_data.t
    if t == "close":
        left = await svc.close_day(master, day, callback.from_user.id)
        await callback.answer(f"День закрыт. Записи ({left}) не трогал, их отменяйте вручную" if left
                              else "День закрыт", show_alert=bool(left))
    elif t == "open":
        await svc.open_day(master, day)
        await callback.answer("День открыт")
    elif t:
        start = datetime.strptime(callback_data.d + t, "%Y%m%d%H%M").replace(tzinfo=svc.tz)
        closed = await svc.toggle_closure(master, start, callback.from_user.id)
        await callback.answer(f"{start:%H:%M} " + ("закрыто" if closed else "открыто"))
    else:
        await callback.answer()
    await _render_grid(callback, svc, master.id, day)


# --- выгрузка ----------------------------------------------------------------------------

def _month_start(d: date) -> date:
    return d.replace(day=1)


def period_bounds(period: str, today: date) -> tuple[date, date]:
    """Период как [начало, конец), конец не включается."""
    if period == "today":
        return today, today + timedelta(days=1)
    if period == "week":
        return today, today + timedelta(days=7)
    if period == "month":
        start = _month_start(today)
        return start, _month_start(start + timedelta(days=32))
    if period == "prev_month":
        end = _month_start(today)
        return _month_start(end - timedelta(days=1)), end
    raise ValueError(period)


def parse_period(text: str) -> tuple[date, date] | None:
    m = re.fullmatch(r"\s*(\d{1,2}\.\d{1,2}\.\d{4})\s*[-–]\s*(\d{1,2}\.\d{1,2}\.\d{4})\s*", text or "")
    if not m:
        return None
    try:
        start, end = (datetime.strptime(x, "%d.%m.%Y").date() for x in m.groups())
    except ValueError:
        return None
    if end < start:
        return None
    return start, end + timedelta(days=1)


async def _send_export(message: Message, state: FSMContext, svc: BookingService, start: date, end: date):
    dir_id, master_id = await _filter(state)
    s, e = svc.day_range(start)[0], svc.day_range(end)[0]
    bookings = await svc.list_bookings(s, e, dir_id, master_id)
    data = build_xlsx(bookings, svc.catalog, svc.tz)
    last = end - timedelta(days=1)
    name = f"bookings_{start:%Y%m%d}-{last:%Y%m%d}.xlsx"
    caption = f"Записи с {start:%d.%m.%Y} по {last:%d.%m.%Y}: {len(bookings)}"
    label = _filter_label(svc.catalog, dir_id, master_id)
    if label != "все":
        caption += f"\nФильтр: {escape(label)}"
    await message.answer_document(BufferedInputFile(data, filename=name), caption=caption)


@router.callback_query(AdminCb.filter(F.view == "export"))
async def admin_export(callback: CallbackQuery):
    await callback.message.edit_text("Выгрузка в Excel: за какой период?", reply_markup=kb.export_kb())
    await callback.answer()


@router.callback_query(ExportCb.filter())
async def admin_export_pick(callback: CallbackQuery, callback_data: ExportCb, state: FSMContext,
                            svc: BookingService):
    if callback_data.period == "custom":
        await state.set_state(AdminForm.export_period)
        await callback.message.answer("Пришлите период в виде 01.11.2026-30.11.2026")
        return await callback.answer()
    start, end = period_bounds(callback_data.period, svc.now().date())
    await callback.answer("Готовлю файл...")
    await _send_export(callback.message, state, svc, start, end)


@router.message(AdminForm.export_period, F.text)
async def admin_export_custom(message: Message, state: FSMContext, svc: BookingService):
    period = parse_period(message.text)
    if not period:
        return await message.answer("Не понял период. Нужно так: 01.11.2026-30.11.2026")
    if (period[1] - period[0]).days > 366:
        return await message.answer("Давайте не больше года за раз")
    await state.set_state(None)
    await _send_export(message, state, svc, *period)

