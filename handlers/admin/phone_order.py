"""Админ: приём заказа по телефону."""
import time

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db as dbmod
from database.repositories import locations as loc_repo
from database.repositories import menu as menu_repo
from database.repositories import orders as orders_repo
from handlers.admin import orders_admin
from keyboards import admin as adm_kb
from services import auth, pricing, phone as phone_service, queue as queue_service
from states.states import PhoneOrder

router = Router()

CAT_LABELS = {"fries": "Картофель фри", "drink": "Напитки", "other": "Другое"}


def _order_title(mode="phone"):
    return "🏪 <b>Заказ офлайн</b>" if mode == "offline" else "➕ <b>Заказ по телефону</b>"


def _po_header(loc, items, mode="phone"):
    loc_name = loc["name"] if loc else "—"
    head = f"{_order_title(mode)}\n📍 Точка: <b>{loc_name}</b>\n"
    if items:
        lines = "\n".join(f"• {pricing.item_name(it)} — {pricing.money(pricing.item_price(it))}"
                          for it in items)
        head += (f"\n<b>В заказе:</b>\n{lines}\n"
                 f"Итого: <b>{pricing.money(pricing.order_price(items))}</b>\n")
    return head + "\n"


async def _begin(msg, state, loc, mode="phone"):
    await state.set_state(PhoneOrder.building)
    await state.update_data(location_id=loc["id"], items=[], size_id=None,
                            shawarma_id=None, addons=[], mode=mode)
    async with dbmod.db() as conn:
        codes = await menu_repo.list_categories(conn, loc["id"])
    await msg.edit_text(_po_header(loc, [], mode) + "Что добавить в заказ?",
                        reply_markup=adm_kb.po_categories(codes))


async def _start_order(cq: CallbackQuery, state: FSMContext, mode: str):
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        loc_ids = set(await auth.allowed_locations(conn, cq.from_user.id))
        locs = [r for r in await loc_repo.list_locations(conn) if r["id"] in loc_ids]
    if not locs:
        await cq.answer("Нет доступных точек", show_alert=True)
        return
    await cq.answer()
    if len(locs) == 1:
        await _begin(cq.message, state, locs[0], mode=mode)
        return
    if mode == "offline":
        await cq.message.edit_text("📍 <b>Выберите точку</b> для заказа офлайн:",
                                   reply_markup=adm_kb.offline_locations(locs))
    else:
        await cq.message.edit_text("📍 <b>Выберите точку</b> для заказа по телефону:",
                                   reply_markup=adm_kb.phone_locations(locs))


@router.callback_query(F.data == "adm:phone")
async def cb_phone_start(cq: CallbackQuery, state: FSMContext):
    await _start_order(cq, state, "phone")


@router.callback_query(F.data == "adm:offline")
async def cb_offline_start(cq: CallbackQuery, state: FSMContext):
    await _start_order(cq, state, "offline")


async def _select_loc(cq: CallbackQuery, state: FSMContext, mode: str):
    loc_id = int(cq.data.split(":")[2])
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        if not await auth.can_access_location(conn, cq.from_user.id, loc_id):
            await cq.answer("Нет доступа к точке", show_alert=True)
            return
        loc = await loc_repo.get_location(conn, loc_id)
    if not loc:
        await cq.answer("Точка не найдена", show_alert=True)
        return
    await cq.answer()
    await _begin(cq.message, state, loc, mode=mode)


@router.callback_query(F.data.startswith("adm:phone_loc:"))
async def cb_phone_loc(cq: CallbackQuery, state: FSMContext):
    await _select_loc(cq, state, "phone")


@router.callback_query(F.data.startswith("adm:offline_loc:"))
async def cb_offline_loc(cq: CallbackQuery, state: FSMContext):
    await _select_loc(cq, state, "offline")


@router.callback_query(PhoneOrder.building, F.data == "po:home")
async def cb_po_home(cq: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    loc_id = data.get("location_id")
    items = list(data.get("items") or [])
    mode = data.get("mode", "phone")
    async with dbmod.db() as conn:
        loc = await loc_repo.get_location(conn, loc_id)
        codes = await menu_repo.list_categories(conn, loc_id)
    await cq.answer()
    await cq.message.edit_text(_po_header(loc, items, mode) + "Что добавить в заказ?",
                               reply_markup=adm_kb.po_categories(codes))


@router.callback_query(PhoneOrder.building, F.data == "po:cancel")
@router.callback_query(PhoneOrder.waiting_confirm, F.data == "po:cancel")
async def cb_po_cancel(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer("Отменено")
    await orders_admin.render_queue(cq)


@router.callback_query(PhoneOrder.building, F.data.startswith("po:cat:"))
async def cb_po_cat(cq: CallbackQuery, state: FSMContext):
    cat = cq.data.split(":", 2)[2]
    data = await state.get_data()
    loc_id = data.get("location_id")
    mode = data.get("mode", "phone")
    await cq.answer()
    async with dbmod.db() as conn:
        loc = await loc_repo.get_location(conn, loc_id)
        if cat == "shawarma":
            sizes = await menu_repo.list_sizes(conn, loc_id)
        else:
            products = await menu_repo.list_products(conn, category=cat, location_id=loc_id)
    if cat == "shawarma":
        await state.update_data(size_id=None, shawarma_id=None, addons=[])
        await cq.message.edit_text(
            _po_header(loc, data.get("items") or [], mode) + "<b>Выберите размер</b>",
            reply_markup=adm_kb.po_sizes(sizes))
        return
    title = CAT_LABELS.get(cat, "Меню")
    if not products:
        await cq.message.edit_text(
            f"В категории «{title}» пока пусто.",
            reply_markup=adm_kb.ikb([[("← Назад", "po:home")],
                                     [("❌ Отмена", "po:cancel")]]))
        return
    await cq.message.edit_text(f"{_order_title(mode)}\n\n<b>{title}</b>",
                               reply_markup=adm_kb.po_products(products))


@router.callback_query(PhoneOrder.building, F.data.startswith("po:sz:"))
async def cb_po_sz(cq: CallbackQuery, state: FSMContext):
    size_id = int(cq.data.split(":")[2])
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
    mode = data.get("mode", "phone")
    await cq.message.edit_text(
        f"{_order_title(mode)}\n<b>{size['name']}</b>\n\n<b>Какая шаурма?</b>",
        reply_markup=adm_kb.po_shawarmas(shawarmas, size["price"]))


@router.callback_query(PhoneOrder.building, F.data.startswith("po:sh:"))
async def cb_po_sh(cq: CallbackQuery, state: FSMContext):
    sh_id = int(cq.data.split(":")[2])
    data = await state.get_data()
    loc_id = data.get("location_id")
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data.get("size_id"))
        sh = await menu_repo.get_shawarma(conn, sh_id)
        addons = await menu_repo.list_addons(conn, loc_id)
    if not size or not sh:
        await cq.answer("Позиция не найдена", show_alert=True)
        return
    await cq.answer()
    await state.update_data(shawarma_id=sh_id, addons=[])
    await _po_show_addons(cq, state, size, sh, addons)


async def _po_show_addons(cq, state, size, sh, addons):
    data = await state.get_data()
    mode = data.get("mode", "phone")
    chosen = list(data.get("addons") or [])
    chosen_rows = [a for a in addons if a["id"] in chosen]
    total = size["price"] + sh["price_surcharge"] + sum(a["price"] for a in chosen_rows)
    text = (f"{_order_title(mode)}\n"
            f"<b>{size['name'].split(' · ')[0]} · {sh['name']}</b>\n"
            f"Состав: {sh['description'] or '—'}\nИтого: <b>{pricing.money(total)}</b>\n\n"
            "<b>Добавки</b> — можно несколько:")
    await cq.message.edit_text(text, reply_markup=adm_kb.po_addons(addons, chosen))


@router.callback_query(PhoneOrder.building, F.data.startswith("po:ad:"))
async def cb_po_ad(cq: CallbackQuery, state: FSMContext):
    addon_id = int(cq.data.split(":")[2])
    data = await state.get_data()
    loc_id = data.get("location_id")
    chosen = list(data.get("addons") or [])
    if addon_id in chosen:
        chosen.remove(addon_id)
    else:
        chosen.append(addon_id)
    await state.update_data(addons=chosen)
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data.get("size_id"))
        sh = await menu_repo.get_shawarma(conn, data.get("shawarma_id"))
        addons = await menu_repo.list_addons(conn, loc_id)
    if not size or not sh:
        await cq.answer("Позиция не найдена", show_alert=True)
        return
    await cq.answer()
    await _po_show_addons(cq, state, size, sh, addons)


@router.callback_query(PhoneOrder.building, F.data == "po:ad_ok")
async def cb_po_ad_ok(cq: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    loc_id = data.get("location_id")
    items = list(data.get("items") or [])
    async with dbmod.db() as conn:
        size = await menu_repo.get_size(conn, data.get("size_id"))
        sh = await menu_repo.get_shawarma(conn, data.get("shawarma_id"))
        all_addons = await menu_repo.list_addons(conn, loc_id)
    if not size or not sh:
        await cq.answer("Сессия устарела, начните заново", show_alert=True)
        return
    await cq.answer()
    chosen = [a for a in all_addons if a["id"] in (data.get("addons") or [])]
    items.append(pricing.build_shawarma_item(size, sh, chosen))
    await state.update_data(items=items, size_id=None, shawarma_id=None, addons=[])
    await _show_po_cart(cq, state)


@router.callback_query(PhoneOrder.building, F.data.startswith("po:prod:"))
async def cb_po_prod(cq: CallbackQuery, state: FSMContext):
    prod_id = int(cq.data.split(":")[2])
    data = await state.get_data()
    items = list(data.get("items") or [])
    async with dbmod.db() as conn:
        p = await menu_repo.get_product(conn, prod_id)
    if not p:
        await cq.answer("Позиция не найдена", show_alert=True)
        return
    await cq.answer()
    items.append(pricing.build_product_item(p))
    await state.update_data(items=items)
    await _show_po_cart(cq, state)


async def _show_po_cart(cq, state):
    data = await state.get_data()
    loc_id = data.get("location_id")
    items = list(data.get("items") or [])
    mode = data.get("mode", "phone")
    async with dbmod.db() as conn:
        loc = await loc_repo.get_location(conn, loc_id)
        codes = await menu_repo.list_categories(conn, loc_id)
    if items:
        await cq.message.edit_text(_po_header(loc, items, mode),
                                   reply_markup=adm_kb.po_after_add())
    else:
        await cq.message.edit_text(_po_header(loc, items, mode) + "Заказ пока пуст. Что добавить?",
                                   reply_markup=adm_kb.po_categories(codes))


async def _show_po_confirm(msg, state, edit=False):
    data = await state.get_data()
    items = data.get("items") or []
    loc_id = data.get("location_id")
    mode = data.get("mode", "phone")
    async with dbmod.db() as conn:
        loc = await loc_repo.get_location(conn, loc_id)
    lines = "\n".join(f"{i}. {pricing.item_name(it)}" for i, it in enumerate(items, 1))
    total = pricing.order_price(items)
    title = "Проверьте заказ (офлайн)" if mode == "offline" else "Проверьте заказ (по телефону)"
    text = (f"<b>{title}</b>\n\n{lines}\n\n"
            f"Итого: <b>{pricing.money(total)}</b>\n"
            f"📍 Точка: <b>{loc['name'] if loc else '—'}</b>\n\n")
    if mode != "offline":
        text += (f"Имя: <b>{data.get('client_name', '')}</b>\n"
                 f"Телефон: <b>{data.get('client_phone', '')}</b>\n\n")
    text += "Подтвердить?"
    if edit:
        await msg.edit_text(text, reply_markup=adm_kb.po_confirm())
    else:
        await msg.answer(text, reply_markup=adm_kb.po_confirm())


@router.callback_query(PhoneOrder.building, F.data == "po:done")
async def cb_po_done(cq: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not (data.get("items") or []):
        await cq.answer("Заказ пуст — добавьте позиции", show_alert=True)
        return
    await cq.answer()
    if data.get("mode", "phone") == "offline":
        await state.set_state(PhoneOrder.waiting_confirm)
        await _show_po_confirm(cq.message, state, edit=True)
        return
    await state.set_state(PhoneOrder.waiting_name)
    await cq.message.edit_text("Введите имя клиента (как к нему обращаться):")


@router.message(PhoneOrder.waiting_name)
async def proc_po_name(message: Message, state: FSMContext):
    if (message.text or "").strip() == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.")
        await orders_admin.send_queue(message)
        return
    name = (message.text or "").strip()
    if not name or len(name) > 100:
        await message.answer("Напишите, пожалуйста, имя (до 100 символов).")
        return
    await state.update_data(client_name=name)
    await state.set_state(PhoneOrder.waiting_phone)
    await message.answer("Телефон клиента (для связи):")


@router.message(PhoneOrder.waiting_phone)
async def proc_po_phone(message: Message, state: FSMContext):
    if (message.text or "").strip() == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.")
        await orders_admin.send_queue(message)
        return
    phone = phone_service.normalize_phone(message.text or "")
    if not phone:
        await message.answer(
            "Похоже, это не номер. Введите номер в формате +375 XX XXX-XX-XX.")
        return
    await state.update_data(client_phone=phone)
    await state.set_state(PhoneOrder.waiting_confirm)
    await _show_po_confirm(message, state, edit=False)


@router.callback_query(PhoneOrder.waiting_confirm, F.data == "po:confirm")
async def cb_po_confirm(cq: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    items = data.get("items") or []
    loc_id = data.get("location_id")
    mode = data.get("mode", "phone")
    source = "offline" if mode == "offline" else "phone"
    if not items:
        await cq.answer("Заказ пуст", show_alert=True)
        await state.clear()
        return
    async with dbmod.db() as conn:
        loc = await loc_repo.get_location(conn, loc_id)
        if not loc:
            await cq.answer("Точка не найдена", show_alert=True)
            await state.clear()
            return
        now = time.time()
        work = pricing.order_work(items)
        total = pricing.order_price(items)
        active = await orders_repo.list_active(conn, loc_id)
        eta, pos, _ = queue_service.schedule(active, now, extra_work=work,
                                             stations=loc["stations"])
        code = await orders_repo.next_code(conn, now, loc_id)
        await orders_repo.create_order(
            conn, 0, None, data.get("client_name", ""), data.get("client_phone", ""),
            items, total, work, code, location_id=loc_id, source=source)
    await state.clear()
    summary = "; ".join(pricing.item_name(i) for i in items)
    label = "офлайн" if source == "offline" else "по телефону"
    await cq.answer("Заказ создан")
    await cq.message.edit_text(
        f"✅ <b>Заказ #{code} ({label}) принят</b>\n\n{summary}\n"
        f"Сумма: <b>{pricing.money(total)}</b>\n📍 Точка: <b>{loc['name']}</b>\n\n"
        f"📍 В очереди: <b>{pos}-й</b>\n⏱ Готовность примерно {pricing.fmt_time(eta)}",
        reply_markup=adm_kb.ikb([[("📋 Очередь заказов", "adm:list")]]))
