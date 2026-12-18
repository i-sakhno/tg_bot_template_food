"""Меню: категории, сборка шаурмы, добавки, продукты."""
from aiogram import Router, F
from aiogram.types import CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db as dbmod
from database.repositories import menu as menu_repo
from database.repositories import cart as cart_repo
from handlers.admin import orders_admin
from handlers.client import common
from keyboards import client as kb
from services import auth, pricing
from states.states import BuildShawarma

router = Router()

CAT_LABELS = {"fries": "Картофель фри", "drink": "Напитки", "other": "Другое"}


async def menu_payload(conn):
    """Текст и клавиатура меню (категории)."""
    sizes = await menu_repo.list_sizes(conn)
    shawarmas = await menu_repo.list_shawarmas(conn)
    codes = await menu_repo.list_categories(conn)
    sh_available = bool(sizes and shawarmas)
    if not sh_available and not codes:
        return ("🍽 <b>Меню</b>\n\nМеню пока не заполнено — загляните чуть позже.",
                kb.back_menu())
    return ("🍽 <b>Меню</b>\n\nЧто желаете?",
            kb.categories_kb(codes, shawarma_available=sh_available))


@router.callback_query(F.data == "menu")
async def cb_menu(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer()
    async with dbmod.db() as conn:
        text, markup = await menu_payload(conn)
    await cq.message.edit_text(text, reply_markup=markup)


@router.callback_query(F.data == "home")
async def cb_home(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer()
    async with dbmod.db() as conn:
        is_admin = await auth.is_admin(conn, cq.from_user.id)
        if not is_admin:
            text, markup = await common.main_menu_payload(conn, cq.from_user.id)
    if is_admin:
        await orders_admin.render_queue(cq)
        return
    await cq.message.edit_text(text, reply_markup=markup)


@router.callback_query(F.data.startswith("cat:"))
async def cb_category(cq: CallbackQuery, state: FSMContext):
    cat = cq.data.split(":", 1)[1]
    await cq.answer()
    await state.clear()
    async with dbmod.db() as conn:
        if cat == "shawarma":
            sizes = await menu_repo.list_sizes(conn)
            shawarmas = await menu_repo.list_shawarmas(conn)
        else:
            products = await menu_repo.list_products(conn, category=cat)
    if cat == "shawarma":
        if not sizes or not shawarmas:
            await cq.message.edit_text("Шаурма пока недоступна.", reply_markup=kb.back_menu())
            return
        await state.set_state(BuildShawarma.choosing)
        await state.update_data(size_id=None, shawarma_id=None, addons=[])
        await cq.message.edit_text("<b>Выберите размер</b>", reply_markup=kb.sizes(sizes))
        return
    title = CAT_LABELS.get(cat, "Меню")
    if not products:
        await cq.message.edit_text(f"В категории «{title}» пока пусто.", reply_markup=kb.back_menu())
        return
    await cq.message.edit_text(f"<b>{title}</b>", reply_markup=kb.products(products))


@router.callback_query(BuildShawarma.choosing, F.data.startswith("sz:"))
async def cb_size(cq: CallbackQuery, state: FSMContext):
    size_id = int(cq.data.split(":", 1)[1])
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, size_id)
        shawarmas = await menu_repo.list_shawarmas(conn)
    if not size or not size["active"]:
        await cq.answer("Размер недоступен", show_alert=True)
        return
    await cq.answer()
    await state.update_data(size_id=size_id, shawarma_id=None, addons=[])
    await cq.message.edit_text(
        f"<b>{size['name']}</b>\n\n<b>Какая шаурма?</b>\nНажмите ℹ️, чтобы посмотреть состав.",
        reply_markup=kb.shawarmas(shawarmas, size["price"]))


@router.callback_query(BuildShawarma.choosing, F.data.startswith("sh:"))
async def cb_shawarma(cq: CallbackQuery, state: FSMContext):
    sh_id = int(cq.data.split(":", 1)[1])
    data = await state.get_data()
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data.get("size_id"))
        sh = await menu_repo.get_shawarma(conn, sh_id)
        addons = await menu_repo.list_addons(conn)
    if not size or not size["active"] or not sh or not sh["active"]:
        await cq.answer("Позиция недоступна", show_alert=True)
        return
    await cq.answer()
    await state.update_data(shawarma_id=sh_id, addons=[])
    await _show_addons(cq, state, size, sh, addons)


@router.callback_query(F.data.startswith("shinfo:"))
async def cb_shinfo(cq: CallbackQuery):
    sh_id = int(cq.data.split(":", 1)[1])
    async with dbmod.db() as conn:
        sh = await menu_repo.get_shawarma(conn, sh_id)
    if sh:
        await cq.answer(f"{sh['name']}\n\nСостав: {sh['description'] or '—'}", show_alert=True)


@router.callback_query(BuildShawarma.choosing, F.data.startswith("ad:"))
async def cb_addon(cq: CallbackQuery, state: FSMContext):
    addon_id = int(cq.data.split(":", 1)[1])
    data = await state.get_data()
    chosen = list(data.get("addons") or [])
    if addon_id in chosen:
        chosen.remove(addon_id)
    else:
        chosen.append(addon_id)
    await state.update_data(addons=chosen)
    await cq.answer()
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data.get("size_id"))
        sh = await menu_repo.get_shawarma(conn, data.get("shawarma_id"))
        addons = await menu_repo.list_addons(conn)
    if not size or not sh:
        await cq.answer("Сессия устарела, начните заново", show_alert=True)
        return
    await _show_addons(cq, state, size, sh, addons)


@router.callback_query(BuildShawarma.choosing, F.data == "ad_ok")
async def cb_addon_done(cq: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    user_id = cq.from_user.id
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data.get("size_id"))
        sh = await menu_repo.get_shawarma(conn, data.get("shawarma_id"))
        if not size or not sh:
            await cq.answer("Сессия устарела, начните заново", show_alert=True)
            await state.clear()
            return
        all_addons = await menu_repo.list_addons(conn)
        chosen = [a for a in all_addons if a["id"] in (data.get("addons") or [])]
        item = pricing.build_shawarma_item(size, sh, chosen)
        items = await cart_repo.cart_get(conn, user_id)
        items.append(item)
        await cart_repo.cart_set(conn, user_id, items)
        total = pricing.order_price(items)
        n = len(items)
    await state.clear()
    await cq.answer("Добавлено 🥙")
    await cq.message.edit_text(
        f"✅ Добавлено в корзину.\n\nПозиций: <b>{n}</b>\nИтого: <b>{pricing.money(total)}</b>",
        reply_markup=kb.after_add())


@router.callback_query(F.data.startswith("prod:"))
async def cb_product(cq: CallbackQuery):
    prod_id = int(cq.data.split(":", 1)[1])
    user_id = cq.from_user.id
    async with dbmod.db() as conn:
        p = await menu_repo.get_product(conn, prod_id)
        if not p or not p["active"]:
            await cq.answer("Позиция недоступна", show_alert=True)
            return
        item = pricing.build_product_item(p)
        items = await cart_repo.cart_get(conn, user_id)
        items.append(item)
        await cart_repo.cart_set(conn, user_id, items)
        total = pricing.order_price(items)
        n = len(items)
    await cq.answer("Добавлено")
    await cq.message.edit_text(
        f"✅ {p['name']} добавлен.\n\nПозиций: <b>{n}</b>\nИтого: <b>{pricing.money(total)}</b>",
        reply_markup=kb.after_add())


async def _show_addons(cq, state, size, sh, addons):
    data = await state.get_data()
    chosen = list(data.get("addons") or [])
    chosen_rows = [a for a in addons if a["id"] in chosen]
    total = size["price"] + sh["price_surcharge"] + sum(a["price"] for a in chosen_rows)
    text = (f"<b>{size['name'].split(' · ')[0]} · {sh['name']}</b>\n"
            f"Состав: {sh['description'] or '—'}\n"
            f"Итого: <b>{pricing.money(total)}</b>\n\n<b>Добавки</b> — можно несколько:")
    await cq.message.edit_text(text, reply_markup=kb.addons(addons, chosen))
