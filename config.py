"""Настройки бота — читаются из файла .env и переменных окружения.

Приоритет: реальные переменные окружения важнее значений из .env
(load_dotenv(override=False)), что удобно при деплое на хостинг.
"""
import os
import time

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv не установлен — работаем на чистых env
    load_dotenv = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

_ENV_PATH = os.path.join(BASE_DIR, ".env")
if load_dotenv is not None:
    load_dotenv(_ENV_PATH, override=False)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}
# База по умолчанию лежит в каталоге data/ рядом с bot.py; каталог создаётся автоматически.
# Относительный DB_PATH (например, data/shawarma.db) считается от каталога проекта.
DB_PATH = os.environ.get("DB_PATH", "").strip() or os.path.join(DATA_DIR, "shawarma.db")
if not os.path.isabs(DB_PATH):
    DB_PATH = os.path.join(BASE_DIR, DB_PATH)
CURRENCY = os.environ.get("CURRENCY", "BYN")
SHOP_NAME = os.environ.get("SHOP_NAME", "Шаурма у шефа")

# Часовой пояс для отображения времени и границ дня (IANA, напр. Europe/Minsk).
# Не зависит от часового пояса сервера/хостинга (там обычно UTC).
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Minsk").strip() or "Europe/Minsk"
if hasattr(time, "tzset"):
    os.environ["TZ"] = TIMEZONE
    time.tzset()
