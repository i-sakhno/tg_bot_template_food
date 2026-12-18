"""Общие хелперы клиентских обработчиков: точка продаж и главное меню."""
from database.repositories import locations as loc_repo
from keyboards import client as kb
from services import auth


async def current_location(conn, user_id=None):
    """(loc_id, loc_row) единственной точки продаж (или (None, None))."""
    loc = await loc_repo.get_default_location(conn)
    if loc is None:
        return None, None
    return loc["id"], loc


async def main_menu_payload(conn, user_id):
    """Текст и клавиатура главного меню с учётом роли."""
    is_admin = await auth.is_admin(conn, user_id)
    return "Главное меню", kb.main_menu(is_admin)
