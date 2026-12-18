"""Администраторы и их привязка к точкам."""
import time


async def list_admins(conn):
    cur = await conn.execute(
        "SELECT * FROM admins WHERE active=1 ORDER BY is_superadmin DESC, created_at, user_id")
    return await cur.fetchall()


async def get_admin(conn, user_id):
    cur = await conn.execute("SELECT * FROM admins WHERE user_id=? AND active=1", (user_id,))
    return await cur.fetchone()


async def is_admin(conn, user_id):
    return await get_admin(conn, user_id) is not None


async def is_superadmin(conn, user_id):
    row = await get_admin(conn, user_id)
    return bool(row and row["is_superadmin"])


async def admin_location_ids(conn, user_id):
    cur = await conn.execute(
        "SELECT location_id FROM admin_locations WHERE admin_user_id=?", (user_id,))
    return [r["location_id"] for r in await cur.fetchall()]


async def add_admin(conn, user_id, name="", username=None, is_superadmin=0, location_ids=None):
    await conn.execute(
        "INSERT INTO admins(user_id, name, username, is_superadmin, active, created_at) "
        "VALUES(?,?,?,?,1,?) "
        "ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, username=excluded.username, "
        "is_superadmin=excluded.is_superadmin, active=1",
        (user_id, name or "", username, int(bool(is_superadmin)), time.time()))
    if location_ids is not None:
        await set_admin_locations(conn, user_id, location_ids)


async def set_admin_locations(conn, user_id, location_ids):
    await conn.execute("DELETE FROM admin_locations WHERE admin_user_id=?", (user_id,))
    for lid in location_ids:
        await conn.execute(
            "INSERT OR IGNORE INTO admin_locations(admin_user_id, location_id) VALUES(?,?)",
            (user_id, lid))


async def deactivate_admin(conn, user_id):
    await conn.execute("UPDATE admins SET active=0 WHERE user_id=?", (user_id,))
    await conn.execute("DELETE FROM admin_locations WHERE admin_user_id=?", (user_id,))


async def admin_ids_for_location(conn, location_id):
    """ID активных админов, имеющих доступ к точке (суперадмины + привязанные)."""
    cur = await conn.execute(
        "SELECT user_id FROM admins WHERE active=1 AND (is_superadmin=1 OR user_id IN ("
        "SELECT admin_user_id FROM admin_locations WHERE location_id=?))",
        (location_id,))
    return [r["user_id"] for r in await cur.fetchall()]


async def all_admin_ids(conn):
    """ID всех активных администраторов (для уведомлений; точка пока одна)."""
    cur = await conn.execute("SELECT user_id FROM admins WHERE active=1")
    return [r["user_id"] for r in await cur.fetchall()]
