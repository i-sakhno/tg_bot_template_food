"""Подключение к SQLite, схема, миграции и стартовое наполнение меню."""
import os
import time
from contextlib import asynccontextmanager

import aiosqlite

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    stations INTEGER NOT NULL DEFAULT 2,
    working_hours TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    sort INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS admins (
    user_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    username TEXT,
    is_superadmin INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS admin_locations (
    admin_user_id INTEGER NOT NULL,
    location_id INTEGER NOT NULL,
    PRIMARY KEY (admin_user_id, location_id)
);
CREATE TABLE IF NOT EXISTS invite_tokens (
    token TEXT PRIMARY KEY,
    created_by INTEGER,
    location_ids TEXT NOT NULL DEFAULT '[]',
    is_superadmin INTEGER NOT NULL DEFAULT 0,
    expires_at REAL NOT NULL DEFAULT 0,
    used_by INTEGER,
    used_at REAL
);
CREATE TABLE IF NOT EXISTS sizes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    grams INTEGER NOT NULL DEFAULT 0,
    price REAL NOT NULL DEFAULT 0,
    prep_seconds INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    location_id INTEGER
);
CREATE TABLE IF NOT EXISTS shawarmas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price_surcharge REAL NOT NULL DEFAULT 0,
    prep_seconds INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    location_id INTEGER
);
CREATE TABLE IF NOT EXISTS addons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    price REAL NOT NULL DEFAULT 0,
    prep_seconds INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    location_id INTEGER
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL DEFAULT 0,
    prep_seconds INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    location_id INTEGER
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    username TEXT,
    client_name TEXT,
    client_phone TEXT,
    items TEXT NOT NULL,
    total REAL NOT NULL,
    work INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    created_at REAL NOT NULL,
    started_at REAL,
    ready_at REAL,
    done_at REAL,
    location_id INTEGER,
    phone_order INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'telegram'
);
CREATE TABLE IF NOT EXISTS carts (
    user_id INTEGER PRIMARY KEY,
    items TEXT NOT NULL DEFAULT '[]',
    updated_at REAL NOT NULL,
    location_id INTEGER
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status, created_at);
"""

DEFAULT_SIZES = [
    ("Маленькая · 250 г", 250, 9.50, 180, 0),
    ("Средняя · 350 г", 350, 12.50, 240, 1),
    ("Большая · 480 г", 480, 15.50, 300, 2),
]
DEFAULT_SHAWARMAS = [
    ("Классическая от шефа", "лаваш, курица, овощи, соус", 0.0, 0, 0),
    ("Мексиканская", "лаваш, говядина, фасоль, кукуруза, острый соус", 1.50, 30, 1),
    ("Острая", "лаваш, курица, перец чили, острый соус", 0.50, 20, 2),
    ("Сырная", "лаваш, курица, двойной сыр, соус", 2.00, 30, 3),
    ("Вегетарианская", "лаваш, овощи, фалафель, соус", 1.00, 20, 4),
]
DEFAULT_ADDONS = [
    ("Двойной сыр", 2.00, 20, 0),
    ("Халапеньо", 1.50, 10, 1),
    ("Двойное мясо", 4.00, 40, 2),
    ("Соус чесночный", 1.00, 5, 3),
    ("Картофель фри", 3.50, 180, 4),
    ("Напиток 0.5", 2.50, 10, 5),
]
DEFAULT_PRODUCTS = [
    ("fries", "Картофель фри", "Хрустящий картофель", 3.50, 180, 0),
    ("fries", "Картофель по-деревенски", "Дольками со специями", 4.00, 200, 1),
    ("drink", "Напиток 0.5", "Кола / Спрайт / Фанта", 2.50, 10, 0),
    ("drink", "Чай", "Чёрный / зелёный", 1.50, 120, 1),
    ("drink", "Кофе", "Американо", 2.00, 120, 2),
]


def _db_path() -> str:
    """Возвращает путь к файлу БД, создавая каталог под неё (по умолчанию data/) при необходимости."""
    path = config.DB_PATH
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    return path


@asynccontextmanager
async def db():
    """Контекст соединения: по выходу делает commit и закрывает соединение."""
    conn = await aiosqlite.connect(_db_path())
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL")
    await conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        await conn.commit()
    finally:
        await conn.close()


async def _columns(conn, table):
    cur = await conn.execute(f"PRAGMA table_info({table})")
    return {row["name"] for row in await cur.fetchall()}


async def init_db():
    conn = await aiosqlite.connect(_db_path())
    conn.row_factory = aiosqlite.Row
    await conn.executescript(SCHEMA)

    # Миграции для уже существующих БД: добавляем недостающие колонки.
    cols = await _columns(conn, "orders")
    had_source = "source" in cols
    for col, ddl in (
        ("client_name", "TEXT"),
        ("client_phone", "TEXT"),
        ("done_at", "REAL"),
        ("location_id", "INTEGER"),
        ("phone_order", "INTEGER NOT NULL DEFAULT 0"),
        ("source", "TEXT NOT NULL DEFAULT 'telegram'"),
    ):
        if col not in cols:
            await conn.execute(f"ALTER TABLE orders ADD COLUMN {col} {ddl}")
    if not had_source:
        # Заказы, оформленные по телефону до появления колонки source.
        await conn.execute("UPDATE orders SET source='phone' WHERE phone_order=1")

    for table in ("sizes", "shawarmas", "addons", "products"):
        cols = await _columns(conn, table)
        if "location_id" not in cols:
            await conn.execute(f"ALTER TABLE {table} ADD COLUMN location_id INTEGER")

    cols = await _columns(conn, "carts")
    if "location_id" not in cols:
        await conn.execute("ALTER TABLE carts ADD COLUMN location_id INTEGER")

    await _seed(conn)
    await conn.commit()
    await conn.close()


async def _seed(conn):
    cur = await conn.execute("SELECT COUNT(*) n FROM sizes")
    if (await cur.fetchone())["n"] == 0:
        await conn.executemany(
            "INSERT INTO sizes(name, grams, price, prep_seconds, sort) VALUES(?,?,?,?,?)",
            DEFAULT_SIZES)

    cur = await conn.execute("SELECT COUNT(*) n FROM shawarmas")
    if (await cur.fetchone())["n"] == 0:
        await conn.executemany(
            "INSERT INTO shawarmas(name, description, price_surcharge, prep_seconds, sort) VALUES(?,?,?,?,?)",
            DEFAULT_SHAWARMAS)

    cur = await conn.execute("SELECT COUNT(*) n FROM addons")
    if (await cur.fetchone())["n"] == 0:
        await conn.executemany(
            "INSERT INTO addons(name, price, prep_seconds, sort) VALUES(?,?,?,?)",
            DEFAULT_ADDONS)

    cur = await conn.execute("SELECT COUNT(*) n FROM products")
    if (await cur.fetchone())["n"] == 0:
        await conn.executemany(
            "INSERT INTO products(category, name, description, price, prep_seconds, sort) VALUES(?,?,?,?,?,?)",
            DEFAULT_PRODUCTS)

    # Точка продаж по умолчанию (обратная совместимость и первая точка).
    cur = await conn.execute("SELECT id FROM locations WHERE active=1 ORDER BY sort, id LIMIT 1")
    row = await cur.fetchone()
    if row is None:
        cur = await conn.execute("SELECT id FROM locations ORDER BY sort, id LIMIT 1")
        row = await cur.fetchone()
    if row is None:
        cur = await conn.execute(
            "INSERT INTO locations(name, address, stations, working_hours, active, sort, created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            ("Основная", "", config.STATIONS, "", 1, 0, time.time()))
        default_location_id = cur.lastrowid
    else:
        default_location_id = row["id"]

    # Суперадмины из env автоматически попадают в таблицу admins.
    for uid in config.ADMIN_IDS:
        await conn.execute(
            "INSERT INTO admins(user_id, name, is_superadmin, active, created_at) "
            "VALUES(?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET is_superadmin=1, active=1",
            (uid, "", 1, 1, time.time()))

    # Старые заказы без точки привязываем к точке по умолчанию.
    await conn.execute(
        "UPDATE orders SET location_id=? WHERE location_id IS NULL", (default_location_id,))
