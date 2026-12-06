"""Заказы."""
import json
import time

from .kv import kv_get, kv_set


async def next_code(conn, now):
    """Дневной номер заказа: 001, 002, ... (сбрасывается в 00:00)."""
    day = time.strftime("%y%m%d", time.localtime(now))
    key = "seq:" + day
    n = int(await kv_get(conn, key, "0")) + 1
    await kv_set(conn, key, n)
    return f"{n:03d}"


async def create_order(conn, user_id, username, client_name, client_phone, items, total, work, code):
    cur = await conn.execute(
        "INSERT INTO orders(code, user_id, username, client_name, client_phone, items, total, work, status, created_at) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'new', ?)",
        (code, user_id, username, client_name, client_phone,
         json.dumps(items, ensure_ascii=False), total, work, time.time()),
    )
    return cur.lastrowid


async def get_order(conn, order_id):
    cur = await conn.execute("SELECT * FROM orders WHERE id=?", (order_id,))
    return await cur.fetchone()


async def list_active(conn):
    cur = await conn.execute(
        "SELECT * FROM orders WHERE status IN ('new', 'cooking') ORDER BY created_at, id")
    return await cur.fetchall()


async def list_pending(conn):
    """Заказы, которые админ ещё не закрыл: new, cooking, ready."""
    cur = await conn.execute(
        "SELECT * FROM orders WHERE status IN ('new', 'cooking', 'ready') ORDER BY created_at, id")
    return await cur.fetchall()


async def list_by_user(conn, user_id, since=None, limit=10):
    if since is not None:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE user_id=? AND created_at > ? ORDER BY id DESC LIMIT ?",
            (user_id, since, limit))
    else:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))
    return await cur.fetchall()


async def set_status(conn, order_id, status, now):
    if status == "cooking":
        await conn.execute("UPDATE orders SET status=?, started_at=? WHERE id=?", (status, now, order_id))
    elif status == "ready":
        await conn.execute("UPDATE orders SET status=?, ready_at=? WHERE id=?", (status, now, order_id))
    elif status == "done":
        await conn.execute("UPDATE orders SET status=?, done_at=? WHERE id=?", (status, now, order_id))
    else:
        await conn.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
