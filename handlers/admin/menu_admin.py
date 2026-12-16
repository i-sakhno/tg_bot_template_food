"""Админ: управление меню (CRUD размеров, видов, добавок, продуктов)."""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db as dbmod
from database.repositories import locations as loc_repo
from database.repositories import menu as menu_repo
from keyboards import admin as adm_kb
from services import auth, pricing
from states.states import AdminMenu

router = Router()

ENTITIES = {
    "sizes": "Размеры",
    "shawarmas": "Виды шаурмы",
    "addons": "Добавки",
    "products": "Напитки и фри",
}


def parse_scope(s):
    return None if s == "common" else int(s)


def _current_value(row, field):
    """Отображаемое текущее значение поля для подсказки при редактировании."""
    try:
        v = row[field]
    except (KeyError, IndexError):
        return None
    if field in ("price", "price_surcharge"):
        return pricing.money(v)
    if field == "grams":
        return f"{v} г"
    if field == "prep_seconds":
        return f"{v} сек"
    if v in (None, ""):
        return "—"
    return str(v)


async def _menu_scopes_for(conn, user_id):
    """Точки, доступные админу для редактирования меню, и признак суперадмина."""
    is_super = await auth.is_superadmin(conn, user_id)
    all_locs = await loc_repo.list_locations(conn)
    if is_super:
        return all_locs, is_super
    allowed = set(await auth.allowed_locations(conn, user_id))
    return [r for r in all_locs if r["id"] in allowed], is_super


async def _can_scope(conn, user_id, scope):
    if scope is None:
        return await auth.is_superadmin(conn, user_id)
    return await auth.can_access_location(conn, user_id, scope)


def entity_steps(ent):
    if ent == "sizes":
        return [
            ("name", "Введите название размера (например «Средняя»):", "text"),
            ("grams", "Введите вес в граммах (число):", "int"),
            ("price", "Введите цену (например 12.50):", "float"),
            ("prep_seconds", "Введите время готовки в секундах (например 240):", "int"),
        ]
    if ent == "shawarmas":
        return [
            ("name", "Введите название вида (например «Классическая»):", "text"),
            ("description", "Введите состав (например «лаваш, курица, овощи»):", "text"),
            ("price_surcharge", "Введите надбавку к цене (0, если нет):", "float"),
            ("prep_seconds", "Введите добавку ко времени готовки в секундах:", "int"),
        ]
    if ent == "addons":
        return [
            ("name", "Введите название добавки:", "text"),
            ("price", "Введите цену:", "float"),
            ("prep_seconds", "Введите добавку ко времени готовки в секундах:", "int"),
        ]
    if ent == "products":
        return [
            ("category", "Выберите категорию:", "category"),
            ("name", "Введите название (например «Картофель фри»):", "text"),
            ("description", "Введите описание (можно «-»):", "text"),
            ("price", "Введите цену:", "float"),
            ("prep_seconds", "Введите время готовки в секундах:", "int"),
        ]
    return []


@router.callback_query(F.data == "adm:menu")
async def cb_menu_main(cq: CallbackQuery):
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        locs, is_super = await _menu_scopes_for(conn, cq.from_user.id)
    await cq.answer()
    await cq.message.edit_text(
        "<b>Управление меню</b>\nВыберите, что редактируем:",
        reply_markup=adm_kb.menu_scopes(locs, include_common=is_super))


@router.callback_query(F.data.startswith("adm:m:"))
async def cb_scope(cq: CallbackQuery):
    scope_str = cq.data.split(":", 2)[2]
    scope = parse_scope(scope_str)
    async with dbmod.db() as conn:
        if not await _can_scope(conn, cq.from_user.id, scope):
            await cq.answer("Нет доступа", show_alert=True)
            return
        label = "Общее меню (все точки)"
        if scope is not None:
            loc = await loc_repo.get_location(conn, scope)
            label = loc["name"] if loc else f"Точка #{scope}"
    await cq.answer()
    await cq.message.edit_text(f"<b>Меню</b> — {label}\nЧто редактируем?",
                               reply_markup=adm_kb.menu_entities(scope_str))


@router.callback_query(F.data.startswith("adm:ent:"))
async def cb_entity(cq: CallbackQuery):
    parts = cq.data.split(":")
    scope_str, ent = parts[2], parts[3]
    scope = parse_scope(scope_str)
    async with dbmod.db() as conn:
        if not await _can_scope(conn, cq.from_user.id, scope):
            await cq.answer("Нет доступа", show_alert=True)
            return
        rows = await menu_repo.list_entity(conn, ent, scope)
    await cq.answer()
    await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>",
                               reply_markup=adm_kb.entity_list(rows, ent, scope_str))


@router.callback_query(F.data.startswith("adm:add:"))
async def cb_add(cq: CallbackQuery, state: FSMContext):
    parts = cq.data.split(":")
    scope_str, ent = parts[2], parts[3]
    scope = parse_scope(scope_str)
    async with dbmod.db() as conn:
        if not await _can_scope(conn, cq.from_user.id, scope):
            await cq.answer("Нет доступа", show_alert=True)
            return
    await cq.answer()
    await start_form(cq.message, state, ent, None, scope_str, scope)


@router.callback_query(F.data.startswith("adm:edit:"))
async def cb_edit(cq: CallbackQuery, state: FSMContext):
    parts = cq.data.split(":")
    scope_str, ent, eid = parts[2], parts[3], int(parts[4])
    scope = parse_scope(scope_str)
    async with dbmod.db() as conn:
        if not await _can_scope(conn, cq.from_user.id, scope):
            await cq.answer("Нет доступа", show_alert=True)
            return
    await cq.answer()
    await start_form(cq.message, state, ent, eid, scope_str, scope)


@router.callback_query(F.data.startswith("adm:del:"))
async def cb_del_confirm(cq: CallbackQuery):
    parts = cq.data.split(":")
    scope_str, ent, eid = parts[2], parts[3], int(parts[4])
    scope = parse_scope(scope_str)
    async with dbmod.db() as conn:
        if not await _can_scope(conn, cq.from_user.id, scope):
            await cq.answer("Нет доступа", show_alert=True)
            return
        row = await menu_repo.get_entity(conn, ent, eid)
    name = row["name"] if row else f"#{eid}"
    await cq.answer()
    await cq.message.edit_text(
        f"🗑 <b>Удалить позицию?</b>\n\n{ENTITIES[ent]}: <b>{name}</b>",
        reply_markup=adm_kb.confirm_delete(
            yes_cb=f"adm:delok:{scope_str}:{ent}:{eid}",
            no_cb=f"adm:ent:{scope_str}:{ent}"))


@router.callback_query(F.data.startswith("adm:delok:"))
async def cb_del(cq: CallbackQuery):
    parts = cq.data.split(":")
    scope_str, ent, eid = parts[2], parts[3], int(parts[4])
    scope = parse_scope(scope_str)
    async with dbmod.db() as conn:
        if not await _can_scope(conn, cq.from_user.id, scope):
            await cq.answer("Нет доступа", show_alert=True)
            return
        await menu_repo.delete_entity(conn, ent, eid)
        rows = await menu_repo.list_entity(conn, ent, scope)
    await cq.answer("Удалено")
    await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>",
                               reply_markup=adm_kb.entity_list(rows, ent, scope_str))


# --- формы ввода ---


async def start_form(msg, state, ent, eid, scope_str, scope):
    steps = entity_steps(ent)
    prompts = [s[1] for s in steps]
    if eid is not None:
        async with dbmod.db() as conn:
            row = await menu_repo.get_entity(conn, ent, eid)
        if row is not None:
            prompts = []
            for s in steps:
                cur = _current_value(row, s[0])
                prompts.append(s[1] if cur is None else f"{s[1]}\nСейчас: <b>{cur}</b>")
    await state.set_state(AdminMenu.waiting_value)
    await state.update_data(
        entity_type=ent,
        entity_id=eid,
        scope=scope_str,
        steps=[s[0] for s in steps],
        prompts=prompts,
        kinds=[s[2] for s in steps],
        step_index=0,
        fields={"location_id": scope},
    )
    header = (f"✏️ Редактирование: <b>{ENTITIES[ent]}</b>" if eid is not None
              else f"➕ Добавление: <b>{ENTITIES[ent]}</b>")
    first = steps[0]
    kb = adm_kb.category_kb() if first[2] == "category" else adm_kb.cancel_kb()
    await msg.answer(header + "\n\n" + prompts[0], reply_markup=kb)


@router.callback_query(AdminMenu.waiting_value, F.data.startswith("adm:cat:"))
async def cb_cat(cq: CallbackQuery, state: FSMContext):
    cat = cq.data.split(":", 2)[2]
    data = await state.get_data()
    collected = dict(data.get("fields") or {})
    collected["category"] = cat
    await state.update_data(fields=collected)
    await cq.answer()
    await advance_form(cq.message, state)


@router.callback_query(AdminMenu.waiting_value, F.data == "adm:cancel")
async def cb_cancel_form(cq: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    ent = data.get("entity_type")
    scope_str = data.get("scope", "common")
    await state.clear()
    await cq.answer("Отменено")
    async with dbmod.db() as conn:
        if ent:
            scope = parse_scope(scope_str)
            rows = await menu_repo.list_entity(conn, ent, scope)
        else:
            locs, is_super = await _menu_scopes_for(conn, cq.from_user.id)
    if ent:
        await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>",
                                   reply_markup=adm_kb.entity_list(rows, ent, scope_str))
    else:
        await cq.message.edit_text(
            "<b>Управление меню</b>",
            reply_markup=adm_kb.menu_scopes(locs, include_common=is_super))


@router.message(AdminMenu.waiting_value)
async def proc_value(message: Message, state: FSMContext):
    data = await state.get_data()
    steps = data["steps"]
    kinds = data["kinds"]
    idx = data["step_index"]
    field = steps[idx]
    kind = kinds[idx]
    raw = (message.text or "").strip()
    try:
        if kind == "int":
            value = int(raw)
        elif kind == "float":
            value = float(raw)
        else:
            value = raw
    except ValueError:
        await message.answer("Введите корректное значение.")
        return
    collected = dict(data.get("fields") or {})
    collected[field] = value
    await state.update_data(fields=collected)
    await advance_form(message, state)


async def advance_form(msg: Message, state: FSMContext):
    data = await state.get_data()
    steps = data["steps"]
    prompts = data["prompts"]
    kinds = data["kinds"]
    idx = data["step_index"] + 1
    if idx < len(steps):
        await state.update_data(step_index=idx)
        kb = adm_kb.category_kb() if kinds[idx] == "category" else adm_kb.cancel_kb()
        await msg.answer(prompts[idx], reply_markup=kb)
        return
    ent = data["entity_type"]
    eid = data["entity_id"]
    scope_str = data.get("scope", "common")
    scope = parse_scope(scope_str)
    collected = data["fields"]
    async with dbmod.db() as conn:
        await menu_repo.save_entity(conn, ent, collected, eid)
        rows = await menu_repo.list_entity(conn, ent, scope)
    await state.clear()
    name = collected.get("name") or ""
    note = f"✅ Сохранено: «{name}»" if name else "✅ Сохранено."
    await msg.answer(
        f"{note}\n\n<b>{ENTITIES[ent]}</b>",
        reply_markup=adm_kb.entity_list(rows, ent, scope_str))

