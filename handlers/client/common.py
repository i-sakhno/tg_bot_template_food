"""Общие хелперы клиентских обработчиков: текущая точка и главное меню."""
from database.repositories import cart as cart_repo
from database.repositories import locations as loc_repo
from keyboards import client as kb
from services import auth


async def current_location(conn, user_id):
    """(loc_id, loc_row) выбранной активной точки или (None, None)."""
    loc_id = await cart_repo.cart_get_location(conn, user_id)
    if loc_id is None:
        return None, None
    loc = await loc_repo.get_location(conn, loc_id)
    if not loc or not loc["active"]:
        return None, None
    return loc_id, loc


async def main_menu_payload(conn, user_id):
    """Текст и клавиатура главного меню с учётом выбранной точки и роли."""
    is_admin = await auth.is_admin(conn, user_id)
    n_loc = await loc_repo.count_locations(conn)
    _, loc = await current_location(conn, user_id)
    loc_name = loc["name"] if loc else None
    if loc_name:
        text = f"📍 Точка: <b>{loc_name}</b>\n\nГлавное меню"
    else:
        text = "Главное меню"
    show_switcher = loc_name if n_loc > 1 else None
    return text, kb.main_menu(is_admin, location_name=show_switcher)
