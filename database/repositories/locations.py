"""Точки продаж."""
import time


async def list_locations(conn, active_only=True):
    if active_only:
        cur = await conn.execute("SELECT * FROM locations WHERE active=1 ORDER BY sort, id")
    else:
        cur = await conn.execute("SELECT * FROM locations ORDER BY sort, id")
    return await cur.fetchall()


async def get_location(conn, location_id):
    cur = await conn.execute("SELECT * FROM locations WHERE id=?", (location_id,))
    return await cur.fetchone()


async def count_locations(conn, active_only=True):
    if active_only:
        cur = await conn.execute("SELECT COUNT(*) n FROM locations WHERE active=1")
    else:
        cur = await conn.execute("SELECT COUNT(*) n FROM locations")
    return (await cur.fetchone())["n"]


async def save_location(conn, data, location_id=None):
    if location_id is not None:
        cols = ", ".join(f"{k}=?" for k in data)
        await conn.execute(f"UPDATE locations SET {cols} WHERE id=?",
                           list(data.values()) + [location_id])
        return location_id
    data = dict(data)
    data.setdefault("created_at", time.time())
    cols = ", ".join(data.keys())
    ph = ", ".join("?" for _ in data)
    cur = await conn.execute(f"INSERT INTO locations({cols}) VALUES({ph})", list(data.values()))
    return cur.lastrowid


async def delete_location(conn, location_id):
    """Удалить точку: если есть заказы — мягко (active=0), иначе физически."""
    cur = await conn.execute("SELECT COUNT(*) n FROM orders WHERE location_id=?", (location_id,))
    has_orders = (await cur.fetchone())["n"] > 0
    await conn.execute("DELETE FROM admin_locations WHERE location_id=?", (location_id,))
    if has_orders:
        await conn.execute("UPDATE locations SET active=0 WHERE id=?", (location_id,))
        return False
    await conn.execute("DELETE FROM locations WHERE id=?", (location_id,))
    return True


async def get_default_location(conn):
    """Единственная (основная) точка продаж. Пока точка одна — берём первую активную."""
    cur = await conn.execute("SELECT * FROM locations WHERE active=1 ORDER BY sort, id LIMIT 1")
    row = await cur.fetchone()
    if row is not None:
        return row
    cur = await conn.execute("SELECT * FROM locations ORDER BY sort, id LIMIT 1")
    return await cur.fetchone()
