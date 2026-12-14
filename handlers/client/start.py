"""Старт, выбор точки, главное меню, «сколько ждать»."""
import json
import time

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery

import config
from database import db as dbmod
from database.repositories import admins as admins_repo
from database.repositories import cart as cart_repo
from database.repositories import invites as invites_repo
from database.repositories import locations as loc_repo
from database.repositories import menu as menu_repo
from database.repositories import orders as orders_repo
from handlers.admin import orders_admin
from handlers.client import common
from keyboards import client as kb
from services import auth, pricing, queue as queue_service

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    # Снимаем возможную reply-клавиатуру (например, «Поделиться номером»).
    await message.answer(
        f"<b>{config.SHOP_NAME}</b> 🥙\n\nСобираем шаурму на гриле.",
        reply_markup=kb.remove_kb())

    parts = (message.text or "").split(maxsplit=1)
    payload = parts[1].strip() if len(parts) == 2 else ""
    if payload.startswith("join_"):
        await _process_invite(message, payload[len("join_"):])
        return

    user_id = message.from_user.id
    async with dbmod.db() as conn:
        is_admin = await auth.is_admin(conn, user_id)
    if is_admin:
        # Для персонала по умолчанию сразу очередь — без меню и лишних переходов.
        await orders_admin.send_queue(message)
        return

    async with dbmod.db() as conn:
        locs = await loc_repo.list_locations(conn)
        if not locs:
            await message.answer("Пока нет доступных точек продаж.")
            return
        if len(locs) == 1:
            await cart_repo.cart_set_location(conn, user_id, locs[0]["id"])
            text, markup = await common.main_menu_payload(conn, user_id)
            await message.answer(text, reply_markup=markup)
            return
    await message.answer("📍 <b>Выберите точку</b>\nГде вам удобно забрать заказ?",
                         reply_markup=kb.locations_kb(locs))


async def _process_invite(message: Message, token: str):
    """Переход по инвайт-ссылке: делаем пользователя администратором."""
    user = message.from_user
    async with dbmod.db() as conn:
        inv = await invites_repo.get_invite(conn, token)
        if not invites_repo.is_invite_valid(inv):
            await message.answer("Ссылка-приглашение недействительна или устарела.")
            return
        loc_ids = json.loads(inv["location_ids"] or "[]")
        await admins_repo.add_admin(
            conn, user.id, name=user.full_name or "", username=user.username,
            is_superadmin=inv["is_superadmin"], location_ids=loc_ids)
        await invites_repo.mark_used(conn, token, user.id)
        locs = await loc_repo.list_locations(conn)
    names = ", ".join(r["name"] for r in locs if r["id"] in loc_ids) or "все точки"
    await message.answer(f"✅ Вы добавлены как администратор: <b>{names}</b>.")
    await orders_admin.send_queue(message)


@router.callback_query(F.data == "choose_loc")
async def cb_choose_loc(cq: CallbackQuery):
    await cq.answer()
    async with dbmod.db() as conn:
        locs = await loc_repo.list_locations(conn)
    if len(locs) <= 1:
        await cq.answer("Доступна одна точка", show_alert=True)
        return
    await cq.message.edit_text("📍 <b>Выберите точку</b>\nГде вам удобно забрать заказ?",
                               reply_markup=kb.locations_kb(locs))


@router.callback_query(F.data.startswith("setloc:"))
async def cb_set_loc(cq: CallbackQuery):
    loc_id = int(cq.data.split(":", 1)[1])
    user_id = cq.from_user.id
    cleared = False
    async with dbmod.db() as conn:
        loc = await loc_repo.get_location(conn, loc_id)
        if not loc or not loc["active"]:
            await cq.answer("Точка недоступна", show_alert=True)
            return
        old_loc = await cart_repo.cart_get_location(conn, user_id)
        items = await cart_repo.cart_get(conn, user_id)
        if old_loc is not None and old_loc != loc_id and items:
            await cart_repo.cart_clear(conn, user_id)
            cleared = True
        await cart_repo.cart_set_location(conn, user_id, loc_id)
        text, markup = await common.main_menu_payload(conn, user_id)
    await cq.answer()
    if cleared:
        text = "Точка изменена — корзина очищена.\n\n" + text
    await cq.message.edit_text(text, reply_markup=markup)


@router.message(Command("menu"))
async def cmd_menu(message: Message):
    user_id = message.from_user.id
    async with dbmod.db() as conn:
        loc_id, _ = await common.current_location(conn, user_id)
        if loc_id is None:
            locs = await loc_repo.list_locations(conn)
            await message.answer("Сначала выберите точку:", reply_markup=kb.locations_kb(locs))
            return
        codes = await menu_repo.list_categories(conn, loc_id)
    await message.answer("🍽 <b>Меню</b>\n\nЧто желаете?", reply_markup=kb.categories_kb(codes))


@router.message(Command("wait"))
async def cmd_wait(message: Message):
    async with dbmod.db() as conn:
        text = await _wait_text(conn, message.from_user.id)
    await message.answer(text, reply_markup=kb.back_menu())


@router.callback_query(F.data == "wait")
async def cb_wait(cq: CallbackQuery):
    await cq.answer()
    async with dbmod.db() as conn:
        text = await _wait_text(conn, cq.from_user.id)
    await cq.message.edit_text(text, reply_markup=kb.back_menu())


async def _wait_text(conn, user_id):
    loc_id, loc = await common.current_location(conn, user_id)
    if loc is None:
        return "📍 Сначала выберите точку — тогда посчитаем очередь."
    now = time.time()
    active = await orders_repo.list_active(conn, loc_id)
    eta, _, _ = queue_service.schedule(active, now, extra_work=420, stations=loc["stations"])
    n = len(active)
    plural = "заказ" if n == 1 else "заказа" if 2 <= n <= 4 else "заказов"
    return (f"📍 Точка: <b>{loc['name']}</b>\n\n"
            f"⏱ Сейчас в очереди: <b>{n}</b> {plural}.\n"
            f"Новый заказ будет готов {pricing.fmt_time(eta)}.")
