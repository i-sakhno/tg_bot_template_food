"""Корзина."""
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

from database import db as dbmod
from database.repositories import cart as cart_repo
from handlers.client import common
from keyboards import client as kb
from services import pricing

router = Router()


def _cart_text(items, loc_name=None):
    head = f"📍 Точка: <b>{loc_name}</b>\n\n" if loc_name else ""
    if not items:
        return head + "🛒 Корзина пуста.\n\nЗагляните в меню — соберём шаурму."
    lines, total = [], 0.0
    for i, it in enumerate(items, 1):
        lines.append(f"{i}. {pricing.item_name(it)} — {pricing.money(pricing.item_price(it))}")
        total += pricing.item_price(it)
    return head + "🛒 <b>Ваш заказ</b>\n\n" + "\n".join(lines) + f"\n\nИтого: <b>{pricing.money(total)}</b>"


@router.message(Command("cart"))
async def cmd_cart(message: Message):
    async with dbmod.db() as conn:
        items = await cart_repo.cart_get(conn, message.from_user.id)
        _, loc = await common.current_location(conn, message.from_user.id)
    await message.answer(_cart_text(items, loc["name"] if loc else None),
                         reply_markup=kb.cart(bool(items)))


@router.callback_query(F.data == "cart")
async def cb_cart(cq: CallbackQuery):
    await cq.answer()
    async with dbmod.db() as conn:
        items = await cart_repo.cart_get(conn, cq.from_user.id)
        _, loc = await common.current_location(conn, cq.from_user.id)
    await cq.message.edit_text(_cart_text(items, loc["name"] if loc else None),
                               reply_markup=kb.cart(bool(items)))


@router.callback_query(F.data == "clear")
async def cb_clear(cq: CallbackQuery):
    await cq.answer("Корзина очищена")
    async with dbmod.db() as conn:
        await cart_repo.cart_clear(conn, cq.from_user.id)
        _, loc = await common.current_location(conn, cq.from_user.id)
    await cq.message.edit_text(_cart_text([], loc["name"] if loc else None),
                               reply_markup=kb.cart(False))
