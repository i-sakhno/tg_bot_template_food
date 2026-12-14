"""Авторизация администраторов и доступ к точкам."""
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
    """ID точек, доступных админу. Для суперадмина — все активные."""
    if await is_superadmin(conn, user_id):
        rows = await loc_repo.list_locations(conn)
        return [r["id"] for r in rows]
    return await admins_repo.admin_location_ids(conn, user_id)


async def can_access_location(conn, user_id, location_id):
    if await is_superadmin(conn, user_id):
        return True
    return location_id in await admins_repo.admin_location_ids(conn, user_id)
