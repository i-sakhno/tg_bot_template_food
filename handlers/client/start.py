"""Старт, главное меню, «сколько ждать»."""
import json
import time

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery

import config
from database import db as dbmod
from database.repositories import admins as admins_repo
from database.repositories import invites as invites_repo
from database.repositories import orders as orders_repo
from handlers.admin import orders_admin
from handlers.client import common
from keyboards import client as kb
from services import auth, pricing, queue as queue_service

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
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
        await orders_admin.send_queue(message)
        return

    async with dbmod.db() as conn:
        _, loc = await common.current_location(conn, user_id)
        if loc is None:
            await message.answer("Пока нет доступной точки продаж.")
            return
        text, markup = await common.main_menu_payload(conn, user_id)
    await message.answer(text, reply_markup=markup)


async def _process_invite(message: Message, token: str):
    user = message.from_user
    async with dbmod.db() as conn:
        inv = await invites_repo.get_invite(conn, token)
        if not invites_repo.is_invite_valid(inv):
            await message.answer("Ссылка-приглашение недействительна или устарела.")
            return
        await admins_repo.add_admin(
            conn, user.id, name=user.full_name or "", username=user.username,
            is_superadmin=inv["is_superadmin"], location_ids=None)
        await invites_repo.mark_used(conn, token, user.id)
    await message.answer("✅ Вы добавлены как администратор.")
    await orders_admin.send_queue(message)


@router.message(Command("menu"))
async def cmd_menu(message: Message):
    from handlers.client.menu import menu_payload
    async with dbmod.db() as conn:
        text, markup = await menu_payload(conn)
    await message.answer(text, reply_markup=markup)


@router.message(Command("wait"))
async def cmd_wait(message: Message):
    async with dbmod.db() as conn:
        text = await _wait_text(conn)
    await message.answer(text, reply_markup=kb.back_menu())


@router.callback_query(F.data == "wait")
async def cb_wait(cq: CallbackQuery):
    await cq.answer()
    async with dbmod.db() as conn:
        text = await _wait_text(conn)
    await cq.message.edit_text(text, reply_markup=kb.back_menu())


async def _wait_text(conn):
    """Ожидание считаем только по времени, которое указал мастер (обратный отсчёт)."""
    now = time.time()
    active = await orders_repo.list_active(conn)
    if not active:
        return "Сейчас очереди нет — ваш заказ возьмём в работу сразу."
    n = len(active)
    plural = "заказ" if n == 1 else "заказа" if 2 <= n <= 4 else "заказов"
    longest = queue_service.max_remaining(active, now)
    if longest is None:
        return (f"🕒 Сейчас в очереди: <b>{n}</b> {plural}.\n"
                "Мастер ещё не указал время готовности — скоро возьмём в работу.")
    return (f"🕒 Сейчас в очереди: <b>{n}</b> {plural}.\n"
            f"⏱ Примерное ожидание: <b>{pricing.fmt_time(longest)}</b> (по оценке мастера).")
