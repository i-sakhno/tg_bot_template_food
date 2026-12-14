"""Корзина пользователя."""
import json
import time


async def cart_get(conn, user_id):
    cur = await conn.execute("SELECT items FROM carts WHERE user_id=?", (user_id,))
    r = await cur.fetchone()
    return json.loads(r["items"]) if r else []


async def cart_set(conn, user_id, items):
    await conn.execute(
        "INSERT INTO carts(user_id, items, updated_at) VALUES(?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET items=excluded.items, updated_at=excluded.updated_at",
        (user_id, json.dumps(items, ensure_ascii=False), time.time()),
    )


async def cart_clear(conn, user_id):
    await cart_set(conn, user_id, [])


async def cart_get_location(conn, user_id):
    """Выбранная клиентом точка (хранится в корзине между сообщениями)."""
    cur = await conn.execute("SELECT location_id FROM carts WHERE user_id=?", (user_id,))
    row = await cur.fetchone()
    return row["location_id"] if row and row["location_id"] is not None else None


async def cart_set_location(conn, user_id, location_id):
    await conn.execute(
        "INSERT INTO carts(user_id, items, updated_at, location_id) VALUES(?, '[]', ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET location_id=excluded.location_id",
        (user_id, time.time(), location_id))
