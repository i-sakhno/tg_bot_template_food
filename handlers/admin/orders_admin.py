"""Админ: очередь заказов и смена статусов (в работу → готово → выдано)."""
import json
import time

from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

from database import db as dbmod
from database.repositories import locations as loc_repo
from database.repositories import orders as orders_repo
from keyboards import admin as adm_kb
from services import auth, pricing, queue as queue_service, notifications

router = Router()


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    async with dbmod.db() as conn:
        is_admin = await auth.is_admin(conn, message.from_user.id)
    if not is_admin:
        await message.answer("Команда только для персонала.")
        return
    await send_queue(message)


@router.callback_query(F.data.in_({"adm:main", "adm:list"}))
async def cb_queue(cq: CallbackQuery):
    async with dbmod.db() as conn:
        is_admin = await auth.is_admin(conn, cq.from_user.id)
    if not is_admin:
        await cq.answer("Только для персонала", show_alert=True)
        return
    await cq.answer()
    await render_queue(cq)


async def _allowed_locations(conn, user_id):
    loc_ids = set(await auth.allowed_locations(conn, user_id))
    if not loc_ids:
        return []
    locs = await loc_repo.list_locations(conn)
    return [r for r in locs if r["id"] in loc_ids]


async def send_queue(message: Message):
    """Показать очередь новым сообщением (для /start и /admin)."""
    async with dbmod.db() as conn:
        text, markup = await queue_payload(conn, message.from_user.id)
    await message.answer(text, reply_markup=markup)


async def render_queue(cq: CallbackQuery):
    """Обновить текущее сообщение очередью (кнопки, уведомления)."""
    async with dbmod.db() as conn:
        text, markup = await queue_payload(conn, cq.from_user.id)
    try:
        await cq.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        # «message is not modified» — очередь не изменилась, это не ошибка.
        if "message is not modified" not in str(e):
            raise


async def queue_payload(conn, user_id):
    """Текст и клавиатура очереди для доступных админу точек."""
    now = time.time()
    is_super = await auth.is_superadmin(conn, user_id)
    locs = await _allowed_locations(conn, user_id)
    loc_ids = [l["id"] for l in locs]
    loc_by_id = {l["id"]: l for l in locs}
    rows = await orders_repo.list_pending_for_locations(conn, loc_ids)

    if not rows:
        return "Очередь пуста ✅", adm_kb.ikb(adm_kb.queue_nav(is_super))

    # ETA считаем в разрезе точки — у каждой свои места на гриле.
    active_by_loc = {}
    for o in rows:
        if o["status"] in queue_service.ACTIVE:
            active_by_loc.setdefault(o["location_id"], []).append(o)
    finish = {}
    for lid, items in active_by_loc.items():
        loc = loc_by_id.get(lid)
        stations = loc["stations"] if loc else None
        finish.update(queue_service.schedule(items, now, stations=stations)[2])

    lines = [f"<b>Очередь: {len(rows)}</b>"]
    kb_rows = []
    for o in rows:
        items = json.loads(o["items"])
        status = queue_service.STATUS[o["status"]]
        left = "" if o["status"] == "ready" else " · " + pricing.fmt_time(
            finish.get(o["id"], now) - now)
        loc = loc_by_id.get(o["location_id"])
        loc_tag = f"📍 {loc['name']}\n" if loc and len(locs) > 1 else ""
        who = f" · 👤 {o['client_name']}" if o["client_name"] else ""
        phone = " · ☎️ по телефону" if o["phone_order"] else ""
        lines.append(f"{loc_tag}<b>#{o['code']}</b> {status}{left}\n"
                     f"{'; '.join(pricing.item_name(i) for i in items)} · "
                     f"{pricing.money(o['total'])}{who}{phone}")
        if o["status"] == "new":
            kb_rows.append([(f"#{o['code']} взять в работу", f"adm:start:{o['id']}")])
        elif o["status"] == "cooking":
            kb_rows.append([(f"#{o['code']} готово", f"adm:ready:{o['id']}")])
        elif o["status"] == "ready":
            kb_rows.append([(f"#{o['code']} выдано", f"adm:done:{o['id']}")])
    kb_rows.extend(adm_kb.queue_nav(is_super))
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
    seq = {"new": 0, "cooking": 1, "ready": 2, "done": 3}
    stale = False
    order = None
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        o = await orders_repo.get_order(conn, order_id)
        if not o:
            await cq.answer("Заказ не найден", show_alert=True)
            return
        if o["location_id"] is not None and not await auth.can_access_location(
                conn, cq.from_user.id, o["location_id"]):
            await cq.answer("Нет доступа к этой точке", show_alert=True)
            return
        # Защита от устаревших кнопок в старых уведомлениях: статус не откатывается назад.
        stale = seq.get(o["status"], 99) >= seq.get(status, 99)
        if not stale:
            await orders_repo.set_status(conn, order_id, status, time.time())
        order = o
    if stale:
        await cq.answer("Статус уже обновлён", show_alert=True)
        await render_queue(cq)
        return
    await cq.answer("Обновлено")
    if status == "cooking":
        text = f"🔥 Заказ <b>#{order['code']}</b> готовится! Ожидайте."
    elif status == "ready":
        text = f"✅ Заказ <b>#{order['code']}</b> готов!\n\nЗабирайте на кассе. Сумма: {pricing.money(order['total'])}"
    else:
        text = f"✔️ Заказ <b>#{order['code']}</b> выдан. Приятного аппетита!"
    # Заказ по телефону создан админом — клиенту в Telegram писать некому.
    if not order["phone_order"]:
        await notifications.notify_client(cq.bot, order["user_id"], text)
    await render_queue(cq)
