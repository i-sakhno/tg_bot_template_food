"""Меню: категории, сборка шаурмы, добавки, продукты."""
from aiogram import Router, F
from aiogram.types import CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db as dbmod
from database.repositories import menu as menu_repo
from database.repositories import cart as cart_repo
from database.repositories import locations as loc_repo
from handlers.admin import orders_admin
from handlers.client import common
from keyboards import client as kb
from services import auth, pricing
from states.states import BuildShawarma

router = Router()

CAT_LABELS = {"fries": "Картофель фри", "drink": "Напитки", "other": "Другое"}


async def _edit_location_prompt(cq, conn):
    locs = await loc_repo.list_locations(conn)
    await cq.message.edit_text("📍 <b>Выберите точку</b>\nГде вам удобно забрать заказ?",
                               reply_markup=kb.locations_kb(locs))


@router.callback_query(F.data == "menu")
async def cb_menu(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer()
    async with dbmod.db() as conn:
        loc_id, _ = await common.current_location(conn, cq.from_user.id)
        if loc_id is None:
            await _edit_location_prompt(cq, conn)
            return
        codes = await menu_repo.list_categories(conn, loc_id)
    await cq.message.edit_text("🍽 <b>Меню</b>\n\nЧто желаете?", reply_markup=kb.categories_kb(codes))


@router.callback_query(F.data == "home")
async def cb_home(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer()
    async with dbmod.db() as conn:
        is_admin = await auth.is_admin(conn, cq.from_user.id)
        if not is_admin:
            loc_id, _ = await common.current_location(conn, cq.from_user.id)
            if loc_id is None:
                await _edit_location_prompt(cq, conn)
                return
            text, markup = await common.main_menu_payload(conn, cq.from_user.id)
    if is_admin:
        # «Домой» для персонала — это очередь заказов.
        await orders_admin.render_queue(cq)
        return
    await cq.message.edit_text(text, reply_markup=markup)


@router.callback_query(F.data == "client:home")
async def cb_client_home(cq: CallbackQuery, state: FSMContext):
    """Переход в клиентский режим (для админа — по кнопке из очереди)."""
    await state.clear()
    await cq.answer()
    async with dbmod.db() as conn:
        loc_id, _ = await common.current_location(conn, cq.from_user.id)
        if loc_id is None:
            await _edit_location_prompt(cq, conn)
            return
        text, markup = await common.main_menu_payload(conn, cq.from_user.id)
    await cq.message.edit_text(text, reply_markup=markup)


@router.callback_query(F.data.startswith("cat:"))
async def cb_category(cq: CallbackQuery, state: FSMContext):
    cat = cq.data.split(":", 1)[1]
    await cq.answer()
    await state.clear()
    async with dbmod.db() as conn:
        loc_id, _ = await common.current_location(conn, cq.from_user.id)
        if loc_id is None:
            await _edit_location_prompt(cq, conn)
            return
        if cat == "shawarma":
            sizes = await menu_repo.list_sizes(conn, loc_id)
        else:
            products = await menu_repo.list_products(conn, category=cat, location_id=loc_id)
    if cat == "shawarma":
        await state.set_state(BuildShawarma.choosing)
        await state.update_data(size_id=None, shawarma_id=None, addons=[], location_id=loc_id)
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
    data = await state.get_data()
    loc_id = data.get("location_id")
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, size_id)
        shawarmas = await menu_repo.list_shawarmas(conn, loc_id)
    if not size:
        await cq.answer("Размер не найден", show_alert=True)
        return
    await cq.answer()
    await state.update_data(size_id=size_id, shawarma_id=None, addons=[])
    await cq.message.edit_text(
        f"<b>{size['name']}</b>\n\n<b>Какая шаурма?</b>\nНажмите ℹ️, чтобы посмотреть состав.",
        reply_markup=kb.shawarmas(shawarmas, size["price"]))


@router.callback_query(BuildShawarma.choosing, F.data.startswith("sh:"))
async def cb_shawarma(cq: CallbackQuery, state: FSMContext):
    sh_id = int(cq.data.split(":", 1)[1])
    await cq.answer()
    data = await state.get_data()
    loc_id = data.get("location_id")
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data["size_id"])
        sh = await menu_repo.get_shawarma(conn, sh_id)
        addons = await menu_repo.list_addons(conn, loc_id)
    await state.update_data(shawarma_id=sh_id, addons=[])
    await _show_addons(cq, state, size, sh, addons)


@router.callback_query(F.data.startswith("shinfo:"))
async def cb_shinfo(cq: CallbackQuery):
    sh_id = int(cq.data.split(":", 1)[1])
    async with dbmod.db() as conn:
        sh = await menu_repo.get_shawarma(conn, sh_id)
    if sh:
        await cq.answer(f"{sh['name']}\n\nСостав: {sh['description'] or '—'}", show_alert=True)


# --- добавки и продукты ---


@router.callback_query(BuildShawarma.choosing, F.data.startswith("ad:"))
async def cb_addon(cq: CallbackQuery, state: FSMContext):
    addon_id = int(cq.data.split(":", 1)[1])
    data = await state.get_data()
    loc_id = data.get("location_id")
    chosen = list(data.get("addons") or [])
    if addon_id in chosen:
        chosen.remove(addon_id)
    else:
        chosen.append(addon_id)
    await state.update_data(addons=chosen)
    await cq.answer()
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data["size_id"])
        sh = await menu_repo.get_shawarma(conn, data["shawarma_id"])
        addons = await menu_repo.list_addons(conn, loc_id)
    await _show_addons(cq, state, size, sh, addons)


@router.callback_query(BuildShawarma.choosing, F.data == "ad_ok")
async def cb_addon_done(cq: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    loc_id = data.get("location_id")
    user_id = cq.from_user.id
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data["size_id"])
        sh = await menu_repo.get_shawarma(conn, data["shawarma_id"])
        all_addons = await menu_repo.list_addons(conn, loc_id)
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
        if not p:
            await cq.answer("Позиция не найдена", show_alert=True)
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

