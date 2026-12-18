"""Отправка уведомлений админам (в т.ч. по точке) и клиенту."""
import logging

import config
from database.repositories import admins as admins_repo


async def notify_users(bot, ids, text, reply_markup=None):
    for uid in ids:
        if not uid:
            continue
        try:
            await bot.send_message(uid, text, parse_mode="HTML", reply_markup=reply_markup)
        except Exception as e:  # noqa: BLE001
            logging.warning("Не удалось уведомить админа %s: %s", uid, e)


async def notify_admins(bot, text, reply_markup=None):
    await notify_users(bot, config.ADMIN_IDS, text, reply_markup)


async def admin_ids_for_location(conn, location_id):
    """ID админов точки: суперадмины (env + БД) и привязанные к точке."""
    ids = set(config.ADMIN_IDS)
    ids.update(await admins_repo.admin_ids_for_location(conn, location_id))
    return ids


async def notify_client(bot, user_id, text):
    if not user_id:
        return
    try:
        await bot.send_message(user_id, text, parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logging.warning("Не удалось уведомить клиента %s: %s", user_id, e)


async def all_admin_ids(conn):
    """ID всех, кому слать уведомления о заказах: суперадмины из env + все активные админы."""
    ids = set(config.ADMIN_IDS)
    ids.update(await admins_repo.all_admin_ids(conn))
    return ids
