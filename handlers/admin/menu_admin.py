"""Админ: управление меню (CRUD размеров, видов, добавок, продуктов).

Меню одно (общее), редактировать может любой администратор. Позицию можно
быстро выключить/включить — выключенные позиции клиентам не показываются.
"""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db as dbmod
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


def _current_value(row, field):
    try:
        v = row[field]
    except (KeyError, IndexError):
        return None
    if field in ("price", "price_surcharge"):
        return pricing.money(v)
    if field == "grams":
        return f"{v} г"
    if v in (None, ""):
        return "—"
    return str(v)


def entity_steps(ent):
    if ent == "sizes":
        return [
            ("name", "Введите название размера (например «Средняя»):", "text"),
            ("grams", "Введите вес в граммах (число):", "int"),
            ("price", "Введите цену (например 12.50):", "float"),
        ]
    if ent == "shawarmas":
        return [
            ("name", "Введите название вида (например «Классическая»):", "text"),
            ("description", "Введите состав (например «лаваш, курица, овощи»):", "text"),
            ("price_surcharge", "Введите надбавку к цене (0, если нет):", "float"),
        ]
    if ent == "addons":
        return [
            ("name", "Введите название добавки:", "text"),
            ("price", "Введите цену:", "float"),
        ]
    if ent == "products":
        return [
            ("category", "Выберите категорию:", "category"),
            ("name", "Введите название (например «Картофель фри»):", "text"),
            ("description", "Введите описание (можно «-»):", "text"),
            ("price", "Введите цену:", "float"),
        ]
    return []


@router.callback_query(F.data == "adm:menu")
async def cb_menu_main(cq: CallbackQuery):
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
    await cq.answer()
    await cq.message.edit_text(
        "<b>Управление меню</b>\nВыберите раздел:",
        reply_markup=adm_kb.menu_entities())


@router.callback_query(F.data.startswith("adm:ent:"))
async def cb_entity(cq: CallbackQuery):
    ent = cq.data.split(":", 2)[2]
    if ent not in ENTITIES:
        await cq.answer("Неизвестный раздел", show_alert=True)
        return
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        rows = await menu_repo.list_entity(conn, ent)
    await cq.answer()
    await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>",
                               reply_markup=adm_kb.entity_list(rows, ent))


@router.callback_query(F.data.startswith("adm:toggle:"))
async def cb_toggle(cq: CallbackQuery):
    parts = cq.data.split(":")
    ent, eid = parts[2], int(parts[3])
    if ent not in ENTITIES:
        await cq.answer("Неизвестный раздел", show_alert=True)
        return
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        new_state = await menu_repo.toggle_active(conn, ent, eid)
        rows = await menu_repo.list_entity(conn, ent)
    if new_state is None:
        await cq.answer("Позиция не найдена", show_alert=True)
        return
    await cq.answer("Включено" if new_state else "Выключено")
    await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>",
                               reply_markup=adm_kb.entity_list(rows, ent))


@router.callback_query(F.data.startswith("adm:add:"))
async def cb_add(cq: CallbackQuery, state: FSMContext):
    ent = cq.data.split(":", 2)[2]
    if ent not in ENTITIES:
        await cq.answer("Неизвестный раздел", show_alert=True)
        return
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
    await cq.answer()
    await start_form(cq.message, state, ent, None)


@router.callback_query(F.data.startswith("adm:edit:"))
async def cb_edit(cq: CallbackQuery, state: FSMContext):
    parts = cq.data.split(":")
    ent, eid = parts[2], int(parts[3])
    if ent not in ENTITIES:
        await cq.answer("Неизвестный раздел", show_alert=True)
        return
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
    await cq.answer()
    await start_form(cq.message, state, ent, eid)


@router.callback_query(F.data.startswith("adm:del:"))
async def cb_del_confirm(cq: CallbackQuery):
    parts = cq.data.split(":")
    ent, eid = parts[2], int(parts[3])
    if ent not in ENTITIES:
        await cq.answer("Неизвестный раздел", show_alert=True)
        return
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        row = await menu_repo.get_entity(conn, ent, eid)
    name = row["name"] if row else f"#{eid}"
    await cq.answer()
    await cq.message.edit_text(
        f"🗑 <b>Удалить позицию?</b>\n\n{ENTITIES[ent]}: <b>{name}</b>",
        reply_markup=adm_kb.confirm_delete(
            yes_cb=f"adm:delok:{ent}:{eid}",
            no_cb=f"adm:ent:{ent}"))


@router.callback_query(F.data.startswith("adm:delok:"))
async def cb_del(cq: CallbackQuery):
    parts = cq.data.split(":")
    ent, eid = parts[2], int(parts[3])
    if ent not in ENTITIES:
        await cq.answer("Неизвестный раздел", show_alert=True)
        return
    async with dbmod.db() as conn:
        if not await auth.is_admin(conn, cq.from_user.id):
            await cq.answer("Только для персонала", show_alert=True)
            return
        await menu_repo.delete_entity(conn, ent, eid)
        rows = await menu_repo.list_entity(conn, ent)
    await cq.answer("Удалено")
    await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>",
                               reply_markup=adm_kb.entity_list(rows, ent))


async def start_form(msg, state, ent, eid):
    steps = entity_steps(ent)
    prompts = [s[1] for s in steps]
    if eid is not None:
        async with dbmod.db() as conn:
            row = await menu_repo.get_entity(conn, ent, eid)
        if row is not None:
            prompts = []
            for s in steps:
                cur = _current_value(row, s[0])
                prompt = s[1] if cur is None else f"{s[1]}\nСейчас: <b>{cur}</b>"
                if s[2] != "category":
                    prompt += "\n(«-» — оставить как есть)"
                prompts.append(prompt)
    await state.set_state(AdminMenu.waiting_value)
    await state.update_data(
        entity_type=ent,
        entity_id=eid,
        steps=[s[0] for s in steps],
        prompts=prompts,
        kinds=[s[2] for s in steps],
        step_index=0,
        fields={} if eid is not None else {"active": 1},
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
    await state.clear()
    await cq.answer("Отменено")
    async with dbmod.db() as conn:
        rows = await menu_repo.list_entity(conn, ent) if ent else None
    if ent:
        await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>",
                                   reply_markup=adm_kb.entity_list(rows, ent))
    else:
        await cq.message.edit_text(
            "<b>Управление меню</b>",
            reply_markup=adm_kb.menu_entities())


@router.message(AdminMenu.waiting_value)
async def proc_value(message: Message, state: FSMContext):
    data = await state.get_data()
    steps = data["steps"]
    kinds = data["kinds"]
    idx = data["step_index"]
    field = steps[idx]
    kind = kinds[idx]
    raw = (message.text or "").strip()
    editing = data.get("entity_id") is not None
    if editing and raw == "-":
        await advance_form(message, state)
        return
    if not raw:
        await message.answer("Введите значение.")
        return
    try:
        if kind == "int":
            value = int(raw)
        elif kind == "float":
            value = float(raw.replace(",", "."))
        else:
            value = "" if raw == "-" else raw
    except ValueError:
        await message.answer("Введите корректное значение (число).")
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
    eid = data.get("entity_id")
    collected = data.get("fields") or {}
    if eid is not None and not collected:
        async with dbmod.db() as conn:
            rows = await menu_repo.list_entity(conn, ent)
        await state.clear()
        await msg.answer(f"Изменений нет.\n\n<b>{ENTITIES[ent]}</b>",
                         reply_markup=adm_kb.entity_list(rows, ent))
        return
    async with dbmod.db() as conn:
        await menu_repo.save_entity(conn, ent, collected, eid)
        rows = await menu_repo.list_entity(conn, ent)
    await state.clear()
    name = collected.get("name") or ""
    note = f"✅ Сохранено: «{name}»" if name else "✅ Сохранено."
    await msg.answer(f"{note}\n\n<b>{ENTITIES[ent]}</b>",
                     reply_markup=adm_kb.entity_list(rows, ent))
