"""Отправка уведомлений админам и клиенту."""
import logging

import config


async def notify_admins(bot, text, reply_markup=None):
    for uid in config.ADMIN_IDS:
        try:
            await bot.send_message(uid, text, parse_mode="HTML", reply_markup=reply_markup)
        except Exception as e:  # noqa: BLE001
            logging.warning("Не удалось уведомить админа %s: %s", uid, e)


async def notify_client(bot, user_id, text):
    try:
        await bot.send_message(user_id, text, parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logging.warning("Не удалось уведомить клиента %s: %s", user_id, e)
