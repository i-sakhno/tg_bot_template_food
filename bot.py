"""Точка входа: Telegram-бот «Шаурма у шефа» (aiogram 3 + aiosqlite)."""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

import config
from database import db as dbmod
from handlers.admin import menu_admin, orders_admin, locations_admin, admins_admin, phone_order
from handlers.client import start, menu, cart, ordering, my_orders


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN не задан (экспортируйте его в окружение).")

    await dbmod.init_db()

    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())

    dp.include_router(start.router)
    dp.include_router(menu.router)
    dp.include_router(cart.router)
    dp.include_router(ordering.router)
    dp.include_router(my_orders.router)
    dp.include_router(orders_admin.router)
    dp.include_router(menu_admin.router)
    dp.include_router(locations_admin.router)
    dp.include_router(admins_admin.router)
    dp.include_router(phone_order.router)

    logging.info("%s: бот запущен, мест на гриле: %s", config.SHOP_NAME, config.STATIONS)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
