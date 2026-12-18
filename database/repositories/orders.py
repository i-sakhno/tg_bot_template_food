"""Заказы."""
import json
import time

from .kv import kv_get, kv_set


async def next_code(conn, now, location_id=None):
    """Дневной номер заказа: 001, 002, ... в разрезе точки (сброс в 00:00)."""
    day = time.strftime("%y%m%d", time.localtime(now))
    suffix = f":loc{location_id}" if location_id is not None else ""
    key = f"seq:{day}{suffix}"
    n = int(await kv_get(conn, key, "0")) + 1
    await kv_set(conn, key, n)
    return f"{n:03d}"


async def create_order(conn, user_id, username, client_name, client_phone, items, total, work,
                       code, location_id=None, source="telegram"):
    cur = await conn.execute(
        "INSERT INTO orders(code, user_id, username, client_name, client_phone, items, total, "
        "work, status, created_at, location_id, phone_order, source) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?)",
        (code, user_id, username, client_name, client_phone,
         json.dumps(items, ensure_ascii=False), total, work, time.time(),
         location_id, 0 if source == "telegram" else 1, source),
    )
    return cur.lastrowid


async def get_order(conn, order_id):
    cur = await conn.execute("SELECT * FROM orders WHERE id=?", (order_id,))
    return await cur.fetchone()


async def list_active(conn, location_id=None):
    if location_id is None:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE status IN ('new', 'cooking') ORDER BY created_at, id")
    else:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE status IN ('new', 'cooking') AND location_id=? "
            "ORDER BY created_at, id", (location_id,))
    return await cur.fetchall()


async def list_pending(conn, location_id=None):
    """Заказы, которые админ ещё не закрыл: new, cooking, ready."""
    if location_id is None:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE status IN ('new', 'cooking', 'ready') ORDER BY created_at, id")
    else:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE status IN ('new', 'cooking', 'ready') AND location_id=? "
            "ORDER BY created_at, id", (location_id,))
    return await cur.fetchall()


async def _list_for_locations(conn, location_ids, statuses):
    if not location_ids:
        return []
    st_ph = ",".join("?" for _ in statuses)
    loc_ph = ",".join("?" for _ in location_ids)
    cur = await conn.execute(
        f"SELECT * FROM orders WHERE status IN ({st_ph}) AND location_id IN ({loc_ph}) "
        "ORDER BY created_at, id",
        list(statuses) + list(location_ids))
    return await cur.fetchall()


async def list_active_for_locations(conn, location_ids):
    return await _list_for_locations(conn, location_ids, ("new", "cooking"))


async def list_pending_for_locations(conn, location_ids):
    return await _list_for_locations(conn, location_ids, ("new", "cooking", "ready"))


async def list_by_user(conn, user_id, since=None, limit=10):
    if since is not None:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE user_id=? AND created_at > ? ORDER BY id DESC LIMIT ?",
            (user_id, since, limit))
    else:
        cur = await conn.execute(
            "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))
    return await cur.fetchall()


async def list_for_period(conn, since, until, location_ids):
    """Заказы за период [since, until) по списку точек (для отчётов)."""
    if not location_ids:
        return []
    loc_ph = ",".join("?" for _ in location_ids)
    cur = await conn.execute(
        f"SELECT * FROM orders WHERE created_at >= ? AND created_at < ? "
        f"AND location_id IN ({loc_ph}) ORDER BY created_at, id",
        [since, until] + list(location_ids))
    return await cur.fetchall()


async def set_status(conn, order_id, status, now):
    if status == "cooking":
        await conn.execute("UPDATE orders SET status=?, started_at=? WHERE id=?", (status, now, order_id))
    elif status == "ready":
        await conn.execute("UPDATE orders SET status=?, ready_at=? WHERE id=?", (status, now, order_id))
    elif status == "done":
        await conn.execute("UPDATE orders SET status=?, done_at=?, client_phone=NULL WHERE id=?", (status, now, order_id))
    else:
        await conn.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))


async def start_cooking(conn, order_id, now, minutes):
    """Взять заказ в работу и сохранить оценку ожидания (минуты, заданные мастером)."""
    minutes = int(minutes)
    eta_at = now + minutes * 60
    await conn.execute(
        "UPDATE orders SET status='cooking', started_at=?, eta_minutes=?, eta_at=? WHERE id=?",
        (now, minutes, eta_at, order_id))
    return eta_at
