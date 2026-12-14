"""Мои заказы."""
import json
import time

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

import config
from database import db as dbmod
from database.repositories import locations as loc_repo
from database.repositories import orders as orders_repo
from keyboards import client as kb
from services import pricing, queue as queue_service

router = Router()


async def _orders_text(conn, rows, now):
    active_all = await orders_repo.list_active(conn)
    by_loc = {}
    for a in active_all:
        by_loc.setdefault(a["location_id"], []).append(a)
    loc_cache = {}

    async def _loc(lid):
        if lid not in loc_cache:
            loc_cache[lid] = await loc_repo.get_location(conn, lid) if lid else None
        return loc_cache[lid]

    out = ["📋 <b>Мои заказы</b>\n"]
    for o in rows:
        items = json.loads(o["items"])
        status = queue_service.STATUS.get(o["status"], o["status"])
        lid = o["location_id"]
        loc = await _loc(lid)
        extra = ""
        if o["status"] in queue_service.ACTIVE:
            stations = loc["stations"] if loc else config.STATIONS
            finish = queue_service.schedule(by_loc.get(lid, []), now, stations=stations)[2]
            left = finish.get(o["id"], now + o["work"]) - now
            extra = f", {pricing.fmt_time(left)}"
        loc_line = f"\n📍 {loc['name']}" if loc else ""
        out.append(f"<b>#{o['code']}</b> — {status}{extra}\n"
                   f"{', '.join(pricing.item_name(i) for i in items)}\n"
                   f"{pricing.money(o['total'])}{loc_line}")
    return "\n\n".join(out)


@router.message(Command("orders"))
async def cmd_orders(message: Message):
    now = time.time()
    async with dbmod.db() as conn:
        rows = await orders_repo.list_by_user(conn, message.from_user.id, since=now - 86400 * 3, limit=10)
        if not rows:
            await message.answer("У вас пока нет заказов за последние дни.", reply_markup=kb.back_menu())
            return
        text = await _orders_text(conn, rows, now)
    await message.answer(text, reply_markup=kb.back_menu())


@router.callback_query(F.data == "orders")
async def cb_orders(cq: CallbackQuery):
    await cq.answer()
    now = time.time()
    async with dbmod.db() as conn:
        rows = await orders_repo.list_by_user(conn, cq.from_user.id, since=now - 86400 * 3, limit=10)
        if not rows:
            await cq.message.edit_text("У вас пока нет заказов за последние дни.", reply_markup=kb.back_menu())
            return
        text = await _orders_text(conn, rows, now)
    await cq.message.edit_text(text, reply_markup=kb.back_menu())
