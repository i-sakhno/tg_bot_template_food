"""Авторизация администраторов. Точка продаж пока одна — доступ есть у любого админа."""
import config
from database.repositories import admins as admins_repo
from database.repositories import locations as loc_repo


async def is_superadmin(conn, user_id):
    if user_id in config.ADMIN_IDS:
        return True
    return await admins_repo.is_superadmin(conn, user_id)


async def is_admin(conn, user_id):
    if user_id in config.ADMIN_IDS:
        return True
    return await admins_repo.is_admin(conn, user_id)


async def allowed_locations(conn, user_id):
    """ID доступных точек. Пока точка одна — любому админу доступна она (драфт на будущее)."""
    if not await is_admin(conn, user_id):
        return []
    rows = await loc_repo.list_locations(conn)
    return [r["id"] for r in rows]


async def can_access_location(conn, user_id, location_id):
    return await is_admin(conn, user_id)
