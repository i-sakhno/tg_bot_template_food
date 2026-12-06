"""Админ: управление меню (CRUD размеров, видов, добавок, продуктов)."""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

import config
from database import db as dbmod
from database.repositories import menu as menu_repo
from keyboards import admin as adm_kb
from states.states import AdminMenu

router = Router()

ENTITIES = {
    "sizes": "Размеры",
    "shawarmas": "Виды шаурмы",
    "addons": "Добавки",
    "products": "Напитки и фри",
}


def is_admin(user_id):
    return user_id in config.ADMIN_IDS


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
    if not is_admin(cq.from_user.id):
        await cq.answer("Только для персонала", show_alert=True)
        return
    await cq.answer()
    await cq.message.edit_text("<b>Управление меню</b>\nЧто редактируем?", reply_markup=adm_kb.menu_entities())


@router.callback_query(F.data.startswith("adm:ent:"))
async def cb_entity(cq: CallbackQuery):
    if not is_admin(cq.from_user.id):
        await cq.answer("Только для персонала", show_alert=True)
        return
    ent = cq.data.split(":", 2)[2]
    async with dbmod.db() as conn:
        rows = await menu_repo.list_entity(conn, ent)
    await cq.answer()
    await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>", reply_markup=adm_kb.entity_list(rows, ent))


@router.callback_query(F.data.startswith("adm:add:"))
async def cb_add(cq: CallbackQuery, state: FSMContext):
    if not is_admin(cq.from_user.id):
        await cq.answer("Только для персонала", show_alert=True)
        return
    ent = cq.data.split(":", 2)[2]
    await cq.answer()
    await start_form(cq.message, state, ent, None)


@router.callback_query(F.data.startswith("adm:edit:"))
async def cb_edit(cq: CallbackQuery, state: FSMContext):
    if not is_admin(cq.from_user.id):
        await cq.answer("Только для персонала", show_alert=True)
        return
    parts = cq.data.split(":")
    ent = parts[2]
    eid = int(parts[3])
    await cq.answer()
    await start_form(cq.message, state, ent, eid)


@router.callback_query(F.data.startswith("adm:del:"))
async def cb_del(cq: CallbackQuery):
    if not is_admin(cq.from_user.id):
        await cq.answer("Только для персонала", show_alert=True)
        return
    parts = cq.data.split(":")
    ent = parts[2]
    eid = int(parts[3])
    async with dbmod.db() as conn:
        await menu_repo.delete_entity(conn, ent, eid)
        rows = await menu_repo.list_entity(conn, ent)
    await cq.answer("Удалено")
    await cq.message.edit_text(f"<b>{ENTITIES[ent]}</b>", reply_markup=adm_kb.entity_list(rows, ent))


# --- формы ввода ---


async def start_form(msg, state, ent, eid):
    steps = entity_steps(ent)
    await state.set_state(AdminMenu.waiting_value)
    await state.update_data(
        entity_type=ent,
        entity_id=eid,
        steps=[s[0] for s in steps],
        prompts=[s[1] for s in steps],
        kinds=[s[2] for s in steps],
        step_index=0,
        data={},
    )
    header = f"✏️ Редактирование: <b>{ENTITIES[ent]}</b>" if eid is not None else f"➕ Добавление: <b>{ENTITIES[ent]}</b>"
    first = steps[0]
    kb = adm_kb.category_kb() if first[2] == "category" else None
    await msg.answer(header + "\n\n" + first[1], reply_markup=kb)


@router.callback_query(AdminMenu.waiting_value, F.data.startswith("adm:cat:"))
async def cb_cat(cq: CallbackQuery, state: FSMContext):
    cat = cq.data.split(":", 2)[2]
    data = await state.get_data()
    collected = dict(data.get("data") or {})
    collected["category"] = cat
    await state.update_data(data=collected)
    await cq.answer()
    await advance_form(cq.message, state)


@router.callback_query(AdminMenu.waiting_value, F.data == "adm:cancel")
async def cb_cancel_form(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer("Отменено")
    await cq.message.edit_text("<b>Управление меню</b>", reply_markup=adm_kb.menu_entities())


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
    collected = dict(data.get("data") or {})
    collected[field] = value
    await state.update_data(data=collected)
    await advance_form(message, state)


async def advance_form(msg: Message, state: FSMContext):
    data = await state.get_data()
    steps = data["steps"]
    prompts = data["prompts"]
    kinds = data["kinds"]
    idx = data["step_index"] + 1
    if idx < len(steps):
        await state.update_data(step_index=idx)
        kb = adm_kb.category_kb() if kinds[idx] == "category" else None
        await msg.answer(prompts[idx], reply_markup=kb)
        return
    ent = data["entity_type"]
    eid = data["entity_id"]
    collected = data["data"]
    async with dbmod.db() as conn:
        await menu_repo.save_entity(conn, ent, collected, eid)
    await state.clear()
    await msg.answer("✅ Сохранено.", reply_markup=adm_kb.menu_entities())

