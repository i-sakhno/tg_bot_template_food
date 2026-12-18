"""Админ: очередь заказов и смена статусов (в работу → готово → выдано).

При взятии заказа в работу мастер выбирает примерное время ожидания
(5–30 минут) — клиент видит именно это время с обратным отсчётом.
"""
import json
import time

from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, BufferedInputFile

from database import db as dbmod
from database.repositories import locations as loc_repo
from database.repositories import orders as orders_repo
from keyboards import admin as adm_kb
from services import auth, pricing, queue as queue_service, notifications, stats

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
        if "message is not modified" not in str(e):
            raise


def _eta_left_text(o, now):
    """« · осталось ~X мин (до HH:MM)» по времени, которое указал мастер."""
    left = queue_service.remaining(o, now)
    if left is None:
        return ""
    t = queue_service.eta_at(o)
    tail = f" (до {time.strftime('%H:%M', time.localtime(t))})" if t else ""
    return f" · осталось {pricing.fmt_time(left)}{tail}"


async def queue_payload(conn, user_id):
    """Текст и клавиатура очереди (точка пока одна — все активные заказы)."""
    now = time.time()
    is_super = await auth.is_superadmin(conn, user_id)
    rows = await orders_repo.list_pending(conn)
    if not rows:
        return "Очередь пуста ✅", adm_kb.ikb(adm_kb.queue_nav(is_super))

    lines = [f"<b>Очередь: {len(rows)}</b>"]
    kb_rows = []
    for o in rows:
        items = json.loads(o["items"])
        status = queue_service.STATUS[o["status"]]
        left = _eta_left_text(o, now) if o["status"] == "cooking" else ""
        who = f" · 👤 {o['client_name']}" if o["client_name"] else ""
        phone = {"phone": " · ☎️ по телефону",
                 "offline": " · 🏪 офлайн"}.get(stats.order_source(o), "")
        lines.append(f"<b>#{o['code']}</b> {status}{left}\n"
                     f"{'; '.join(pricing.item_name(i) for i in items)} · "
                     f"{pricing.money(o['total'])}{who}{phone}")
        details_btn = (f"👁 Детали #{o['code']}", f"adm:orderinfo:{o['id']}")
        if o["status"] == "new":
            kb_rows.append([details_btn, (f"🔥 #{o['code']} взять в работу", f"adm:start:{o['id']}")])
        elif o["status"] == "cooking":
            kb_rows.append([details_btn, (f"#{o['code']} готово", f"adm:ready:{o['id']}")])
        elif o["status"] == "ready":
            kb_rows.append([details_btn, (f"#{o['code']} выдано", f"adm:done:{o['id']}")])
    kb_rows.extend(adm_kb.queue_nav(is_super))
    return "\n\n".join(lines), adm_kb.ikb(kb_rows)


_SOURCE_LABELS = {"telegram": "📱 Telegram", "phone": "☎️ По телефону", "offline": "🏪 Офлайн"}


def _order_details_text(o, now):
    items = json.loads(o["items"])
    status = queue_service.STATUS.get(o["status"], o["status"])
    lines = [f"<b>Заказ #{o['code']}</b> — {status}"]
    src = stats.order_source(o)
    lines.append(f"Источник: {_SOURCE_LABELS.get(src, src)}")
    if o["client_name"]:
        lines.append(f"👤 Имя: <b>{o['client_name']}</b>")
    if o["client_phone"]:
        lines.append(f"☎️ Телефон: <b>{o['client_phone']}</b>")
    if o["status"] == "cooking":
        mins = queue_service.eta_minutes(o)
        if mins:
            left = queue_service.remaining(o, now)
            t = queue_service.eta_at(o)
            s = f"⏱ Ожидание (указал мастер): <b>{mins} мин</b>"
            if left is not None:
                s += f", осталось {pricing.fmt_time(left)}"
            if t:
                s += f" (до {time.strftime('%H:%M', time.localtime(t))})"
            lines.append(s)
    lines.append("")
    lines.append("<b>Состав:</b>")
    for i, it in enumerate(items, 1):
        lines.append(f"{i}. {pricing.item_name(it)} — {pricing.money(pricing.item_price(it))}")
    lines.append("")
    lines.append(f"Итого: <b>{pricing.money(o['total'])}</b>")
    lines.append(f"Создан: {time.strftime('%d.%m.%Y %H:%M', time.localtime(o['created_at']))}")
    return "\n".join(lines)


@router.callback_query(F.data.startswith("adm:orderinfo:"))
async def cb_order_info(cq: CallbackQuery):
    order_id = int(cq.data.split(":")[2])
    now = time.time()
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        o = await orders_repo.get_order(conn, order_id)
    if not o:
        await cq.answer("Заказ не найден", show_alert=True)
        return
    await cq.answer()
    await cq.message.edit_text(_order_details_text(o, now),
                               reply_markup=adm_kb.ikb([[("← К очереди", "adm:list")]]))


@router.callback_query(F.data == "adm:closeday")
async def cb_close_day(cq: CallbackQuery):
    now = time.time()
    tm = time.localtime(now)
    start = time.mktime((tm.tm_year, tm.tm_mon, tm.tm_mday, 0, 0, 0, 0, 0, -1))
    end = start + 86400
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        locs = await loc_repo.list_locations(conn, active_only=False)
        loc_ids = [l["id"] for l in locs]
        rows = await orders_repo.list_for_period(conn, start, end, loc_ids)
    await cq.answer()
    if not rows:
        await cq.message.answer("📊 За сегодня заказов ещё нет.")
        return
    loc_by_id = {l["id"]: l for l in locs}
    stat = stats.build_day_stats(rows)
    summary = stats.summary_text(stat, now)
    doc = BufferedInputFile(stats.build_csv(rows, loc_by_id),
                            filename=f"otchet_{time.strftime('%Y-%m-%d', tm)}.csv")
    await cq.message.answer_document(doc, caption=summary)


@router.callback_query(F.data.startswith("adm:start:"))
async def cb_start(cq: CallbackQuery):
    """«Взять в работу» — сначала спрашиваем у мастера время ожидания."""
    order_id = int(cq.data.split(":")[2])
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        o = await orders_repo.get_order(conn, order_id)
    if not o:
        await cq.answer("Заказ не найден", show_alert=True)
        return
    if o["status"] != "new":
        await cq.answer("Статус уже обновлён", show_alert=True)
        await render_queue(cq)
        return
    await cq.answer()
    await cq.message.edit_text(
        f"🔥 <b>Заказ #{o['code']}</b>\n\nЧерез сколько минут будет готов заказ?",
        reply_markup=adm_kb.eta_picker(order_id))


@router.callback_query(F.data.startswith("adm:eta:"))
async def cb_eta(cq: CallbackQuery):
    parts = cq.data.split(":")
    order_id, minutes = int(parts[2]), int(parts[3])
    if not (1 <= minutes <= 180):
        await cq.answer("Некорректное время", show_alert=True)
        return
    now = time.time()
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        o = await orders_repo.get_order(conn, order_id)
        if not o:
            await cq.answer("Заказ не найден", show_alert=True)
            return
        if o["status"] != "new":
            await cq.answer("Статус уже обновлён", show_alert=True)
            await render_queue(cq)
            return
        await orders_repo.start_cooking(conn, order_id, now, minutes)
    await cq.answer(f"В работе · {minutes} мин")
    eta_at = now + minutes * 60
    if stats.order_source(o) == "telegram":
        text = (f"🔥 Заказ <b>#{o['code']}</b> готовится!\n\n"
                f"Ожидайте примерно <b>{minutes} мин</b> "
                f"(ориентировочно в {time.strftime('%H:%M', time.localtime(eta_at))}).")
        await notifications.notify_client(cq.bot, o["user_id"], text)
    await render_queue(cq)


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
        stale = seq.get(o["status"], 99) >= seq.get(status, 99)
        if not stale:
            await orders_repo.set_status(conn, order_id, status, time.time())
        order = o
    if stale:
        await cq.answer("Статус уже обновлён", show_alert=True)
        await render_queue(cq)
        return
    await cq.answer("Обновлено")
    if status == "ready":
        text = f"✅ Заказ <b>#{order['code']}</b> готов!\n\nЗабирайте на кассе. Сумма: {pricing.money(order['total'])}"
    else:
        text = f"✔️ Заказ <b>#{order['code']}</b> выдан. Приятного аппетита!"
    if stats.order_source(order) == "telegram":
        await notifications.notify_client(cq.bot, order["user_id"], text)
    await render_queue(cq)
