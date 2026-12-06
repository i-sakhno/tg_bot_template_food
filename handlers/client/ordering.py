"""Оформление заказа: имя → телефон → подтверждение."""
import time

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

import config
from database import db as dbmod
from database.repositories import cart as cart_repo
from database.repositories import orders as orders_repo
from keyboards import client as kb
from keyboards import admin as adm_kb
from services import pricing, queue as queue_service, notifications
from states.states import OrderCheckout

router = Router()


@router.callback_query(F.data == "checkout")
async def cb_checkout(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    async with dbmod.db() as conn:
        items = await cart_repo.cart_get(conn, cq.from_user.id)
    if not items:
        await cq.message.edit_text("Корзина пуста.", reply_markup=kb.cart(False))
        return
    await state.set_state(OrderCheckout.waiting_name)
    await cq.message.answer("Как я могу к вам обращаться? Напишите имя:")


@router.message(Command("cancel"))
@router.message(OrderCheckout.waiting_name, F.text == "❌ Отмена")
@router.message(OrderCheckout.waiting_phone, F.text == "❌ Отмена")
async def proc_cancel(message: Message, state: FSMContext):
    """Выход из оформления в любой момент (кнопка «Отмена» или /cancel)."""
    await state.clear()
    await message.answer("Оформление отменено.", reply_markup=kb.remove_kb())
    await message.answer("Главное меню",
                         reply_markup=kb.main_menu(message.from_user.id in config.ADMIN_IDS))


@router.message(OrderCheckout.waiting_name)
async def proc_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if not name:
        await message.answer("Напишите, пожалуйста, имя.")
        return
    if len(name) > 100:
        await message.answer("Слишком длинное имя, попробуйте короче.")
        return
    await state.update_data(client_name=name)
    await state.set_state(OrderCheckout.waiting_phone)
    await message.answer("Оставьте, пожалуйста, контактный номер для связи:",
                         reply_markup=kb.contact_kb())


@router.message(OrderCheckout.waiting_phone)
async def proc_phone(message: Message, state: FSMContext):
    if message.contact:
        phone = message.contact.phone_number
    else:
        phone = (message.text or "").strip()
        digits = phone.replace("+", "").replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if not digits.isdigit() or len(digits) < 6:
            await message.answer("Похоже, это не номер. Нажмите кнопку «Поделиться номером» "
                                 "или введите номер цифрами.")
            return
    await state.update_data(client_phone=phone)
    data = await state.get_data()
    async with dbmod.db() as conn:
        items = await cart_repo.cart_get(conn, message.from_user.id)
    lines = "\n".join(f"{i}. {pricing.item_name(it)}" for i, it in enumerate(items, 1))
    total = pricing.order_price(items)
    await state.set_state(OrderCheckout.waiting_confirm)
    # Снимаем reply-клавиатуру «Поделиться номером», чтобы клиент не остался заблокирован.
    await message.answer(
        f"<b>Проверьте заказ</b>\n\n{lines}\n\nИтого: <b>{pricing.money(total)}</b>\n\n"
        f"Имя: <b>{data['client_name']}</b>\nТелефон: <b>{phone}</b>",
        reply_markup=kb.remove_kb())
    await message.answer("Всё верно? Подтвердите заказ:", reply_markup=kb.confirm_kb())


@router.callback_query(OrderCheckout.waiting_confirm, F.data == "confirm")
async def cb_confirm(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    data = await state.get_data()
    user = cq.from_user
    async with dbmod.db() as conn:
        items = await cart_repo.cart_get(conn, user.id)
        if not items:
            await state.clear()
            await cq.message.edit_text("Корзина пуста.", reply_markup=kb.cart(False))
            return
        now = time.time()
        work = pricing.order_work(items)
        total = pricing.order_price(items)
        active = await orders_repo.list_active(conn)
        eta, pos, _ = queue_service.schedule(active, now, extra_work=work)
        code = await orders_repo.next_code(conn, now)
        order_id = await orders_repo.create_order(
            conn, user.id, user.username,
            data["client_name"], data["client_phone"],
            items, total, work, code)
        await cart_repo.cart_clear(conn, user.id)
        ready_at = now + eta
    await state.clear()
    summary = "; ".join(pricing.item_name(i) for i in items)
    await cq.message.edit_text(
        f"✅ <b>Заказ #{code} принят</b>\n\n{summary}\n"
        f"Сумма: <b>{pricing.money(total)}</b>\n\n"
        f"📍 Вы <b>{pos}-й</b> в очереди\n"
        f"⏱ Готовность примерно {pricing.fmt_time(eta)}\n"
        f"🕒 Ориентировочно в {time.strftime('%H:%M', time.localtime(ready_at))}\n\n"
        f"Оплата на кассе. Номер заказа указан на упаковке — мы напишем, когда будет готово.",
        reply_markup=kb.order_done())
    admin_text = (f"🔔 <b>Новый заказ #{code}</b>\n\n{summary}\n"
                  f"Сумма: <b>{pricing.money(total)}</b>\n\n"
                  f"Имя: {data['client_name']}\nТелефон: {data['client_phone']}")
    # Кнопка «Взять в работу» прямо в уведомлении — админу не нужно искать очередь.
    await notifications.notify_admins(cq.bot, admin_text,
                                      reply_markup=adm_kb.new_order(order_id, code))


@router.callback_query(OrderCheckout.waiting_confirm, F.data == "cancel_checkout")
async def cb_cancel_checkout(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer("Оформление отменено")
    await cq.message.edit_text(
        "Главное меню", reply_markup=kb.main_menu(cq.from_user.id in config.ADMIN_IDS))
