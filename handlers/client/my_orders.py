"""Мои заказы."""
import json
import time

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

from database import db as dbmod
from database.repositories import orders as orders_repo
from keyboards import client as kb
from services import pricing, queue as queue_service

router = Router()


def _orders_text(rows, active_rows, now):
    finish = queue_service.schedule(active_rows, now)[2]
    out = ["📋 <b>Мои заказы</b>\n"]
    for o in rows:
        items = json.loads(o["items"])
        status = queue_service.STATUS.get(o["status"], o["status"])
        extra = ""
        if o["status"] in queue_service.ACTIVE:
            left = finish.get(o["id"], now + o["work"]) - now
            extra = f", {pricing.fmt_time(left)}"
        out.append(f"<b>#{o['code']}</b> — {status}{extra}\n"
                   f"{', '.join(pricing.item_name(i) for i in items)}\n{pricing.money(o['total'])}")
    return "\n\n".join(out)


@router.message(Command("orders"))
async def cmd_orders(message: Message):
    now = time.time()
    async with dbmod.db() as conn:
        rows = await orders_repo.list_by_user(conn, message.from_user.id, since=now - 86400 * 3, limit=10)
        active_rows = await orders_repo.list_active(conn)
    if not rows:
        await message.answer("У вас пока нет заказов за последние дни.", reply_markup=kb.back_menu())
        return
    await message.answer(_orders_text(rows, active_rows, now), reply_markup=kb.back_menu())


@router.callback_query(F.data == "orders")
async def cb_orders(cq: CallbackQuery):
    await cq.answer()
    now = time.time()
    async with dbmod.db() as conn:
        rows = await orders_repo.list_by_user(conn, cq.from_user.id, since=now - 86400 * 3, limit=10)
        active_rows = await orders_repo.list_active(conn)
    if not rows:
        await cq.message.edit_text("У вас пока нет заказов за последние дни.", reply_markup=kb.back_menu())
        return
    await cq.message.edit_text(_orders_text(rows, active_rows, now), reply_markup=kb.back_menu())
