"""Админ: очередь заказов и смена статусов (в работу → готово → выдано)."""
import json
import time

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

import config
from database import db as dbmod
from database.repositories import orders as orders_repo
from keyboards import admin as adm_kb
from services import pricing, queue as queue_service, notifications

router = Router()


def is_admin(user_id):
    return user_id in config.ADMIN_IDS


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Команда только для персонала.")
        return
    await send_queue(message)


@router.callback_query(F.data.in_({"adm:main", "adm:list"}))
async def cb_queue(cq: CallbackQuery):
    if not is_admin(cq.from_user.id):
        await cq.answer("Только для персонала", show_alert=True)
        return
    await cq.answer()
    await render_queue(cq)


async def send_queue(message: Message):
    """Показать очередь новым сообщением (для /start и /admin)."""
    text, markup = await queue_payload()
    await message.answer(text, reply_markup=markup)


async def render_queue(cq: CallbackQuery):
    """Обновить текущее сообщение очередью (кнопки, уведомления)."""
    text, markup = await queue_payload()
    await cq.message.edit_text(text, reply_markup=markup)


def _nav_rows():
    return [
        [("🔄 Обновить", "adm:list"), ("🛒 Клиентский режим", "client:home")],
        [("📝 Меню", "adm:menu")],
    ]


async def queue_payload():
    """Текст и клавиатура очереди без привязки к сообщению."""
    now = time.time()
    async with dbmod.db() as conn:
        rows = await orders_repo.list_pending(conn)

    if not rows:
        return "Очередь пуста ✅", adm_kb.ikb(_nav_rows())

    active_rows = [o for o in rows if o["status"] in queue_service.ACTIVE]
    finish = queue_service.schedule(active_rows, now)[2]
    lines = [f"<b>Очередь: {len(rows)}</b> · мест: {config.STATIONS}\n"]
    kb_rows = []
    for o in rows:
        items = json.loads(o["items"])
        status = queue_service.STATUS[o["status"]]
        left = "" if o["status"] == "ready" else " · " + pricing.fmt_time(finish[o["id"]] - now)
        who = f" · 👤 {o['client_name']}" if o["client_name"] else ""
        lines.append(f"<b>#{o['code']}</b> {status}{left}\n"
                     f"{'; '.join(pricing.item_name(i) for i in items)} · {pricing.money(o['total'])}{who}")
        if o["status"] == "new":
            kb_rows.append([(f"#{o['code']} взять в работу", f"adm:start:{o['id']}")])
        elif o["status"] == "cooking":
            kb_rows.append([(f"#{o['code']} готово", f"adm:ready:{o['id']}")])
        elif o["status"] == "ready":
            kb_rows.append([(f"#{o['code']} выдано", f"adm:done:{o['id']}")])
    kb_rows.extend(_nav_rows())
    return "\n\n".join(lines), adm_kb.ikb(kb_rows)


@router.callback_query(F.data.startswith("adm:start:"))
async def cb_start(cq: CallbackQuery):
    await _set_status(cq, int(cq.data.split(":")[2]), "cooking")


@router.callback_query(F.data.startswith("adm:ready:"))
async def cb_ready(cq: CallbackQuery):
    await _set_status(cq, int(cq.data.split(":")[2]), "ready")


@router.callback_query(F.data.startswith("adm:done:"))
async def cb_done(cq: CallbackQuery):
    await _set_status(cq, int(cq.data.split(":")[2]), "done")


async def _set_status(cq, order_id, status):
    if not is_admin(cq.from_user.id):
        await cq.answer("Только для персонала", show_alert=True)
        return
    seq = {"new": 0, "cooking": 1, "ready": 2, "done": 3}
    async with dbmod.db() as conn:
        o = await orders_repo.get_order(conn, order_id)
        if not o:
            await cq.answer("Заказ не найден", show_alert=True)
            return
        # Защита от устаревших кнопок в старых уведомлениях: статус не откатывается назад.
        stale = seq.get(o["status"], 99) >= seq.get(status, 99)
        if not stale:
            await orders_repo.set_status(conn, order_id, status, time.time())
    if stale:
        await cq.answer("Статус уже обновлён", show_alert=True)
        await render_queue(cq)
        return
    await cq.answer("Обновлено")
    if status == "cooking":
        text = f"🔥 Заказ <b>#{o['code']}</b> готовится! Ожидайте."
    elif status == "ready":
        text = f"✅ Заказ <b>#{o['code']}</b> готов!\n\nЗабирайте на кассе. Сумма: {pricing.money(o['total'])}"
    else:
        text = f"✔️ Заказ <b>#{o['code']}</b> выдан. Приятного аппетита!"
    await notifications.notify_client(cq.bot, o["user_id"], text)
    await render_queue(cq)
