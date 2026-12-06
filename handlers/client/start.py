"""Старт, главное меню, «сколько ждать»."""
import time

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery

import config
from database import db as dbmod
from database.repositories import menu as menu_repo
from database.repositories import orders as orders_repo
from handlers.admin import orders_admin
from keyboards import client as kb
from services import pricing, queue as queue_service

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    # Снимаем возможную reply-клавиатуру (например, «Поделиться номером»).
    await message.answer(
        f"<b>{config.SHOP_NAME}</b> 🥙\n\nСобираем шаурму на гриле.",
        reply_markup=kb.remove_kb())
    if message.from_user.id in config.ADMIN_IDS:
        # Для персонала по умолчанию сразу очередь — без меню и лишних переходов.
        await orders_admin.send_queue(message)
        return
    await message.answer("Выберите действие:", reply_markup=kb.main_menu(False))


@router.message(Command("menu"))
async def cmd_menu(message: Message):
    async with dbmod.db() as conn:
        codes = await menu_repo.list_categories(conn)
    await message.answer("🍽 <b>Меню</b>\n\nЧто желаете?", reply_markup=kb.categories_kb(codes))


@router.message(Command("wait"))
async def cmd_wait(message: Message):
    await message.answer(await _wait_text(), reply_markup=kb.back_menu())


@router.callback_query(F.data == "wait")
async def cb_wait(cq: CallbackQuery):
    await cq.answer()
    await cq.message.edit_text(await _wait_text(), reply_markup=kb.back_menu())


async def _wait_text():
    now = time.time()
    async with dbmod.db() as conn:
        active = await orders_repo.list_active(conn)
        eta, _, _ = queue_service.schedule(active, now, extra_work=420)
    n = len(active)
    plural = "заказ" if n == 1 else "заказа" if 2 <= n <= 4 else "заказов"
    return (f"⏱ Сейчас в очереди: <b>{n}</b> {plural}.\n"
            f"Новый заказ будет готов {pricing.fmt_time(eta)}.")
