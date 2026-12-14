"""Админ: управление точками продаж (только суперадмин)."""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db as dbmod
from database.repositories import locations as loc_repo
from keyboards import admin as adm_kb
from services import auth
from states.states import AdminLocation

router = Router()

LOCATION_STEPS = [
    ("name", "Введите название точки (например «ТЦ Галактика»):", "text"),
    ("address", "Введите адрес (можно «-»):", "text"),
    ("stations", "Сколько заказов готовится одновременно (мест на гриле)? Введите число:", "int"),
    ("working_hours", "Введите часы работы (например «10:00–22:00», можно «-»):", "text"),
]


@router.callback_query(F.data == "adm:locations")
async def cb_locations(cq: CallbackQuery):
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        rows = await loc_repo.list_locations(conn, active_only=False)
    await cq.answer()
    await cq.message.edit_text("<b>Точки продаж</b>", reply_markup=adm_kb.location_list(rows))


@router.callback_query(F.data == "adm:loc:add")
async def cb_loc_add(cq: CallbackQuery, state: FSMContext):
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
    await cq.answer()
    await start_location_form(cq.message, state, None)


@router.callback_query(F.data.startswith("adm:loc:edit:"))
async def cb_loc_edit(cq: CallbackQuery, state: FSMContext):
    loc_id = int(cq.data.split(":")[3])
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
    await cq.answer()
    await start_location_form(cq.message, state, loc_id)


@router.callback_query(F.data.startswith("adm:loc:del:"))
async def cb_loc_del(cq: CallbackQuery):
    loc_id = int(cq.data.split(":")[3])
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        removed = await loc_repo.delete_location(conn, loc_id)
        rows = await loc_repo.list_locations(conn, active_only=False)
    await cq.answer("Удалено" if removed else "Точка скрыта (есть заказы)")
    await cq.message.edit_text("<b>Точки продаж</b>", reply_markup=adm_kb.location_list(rows))


@router.callback_query(F.data.startswith("adm:loc:on:"))
async def cb_loc_on(cq: CallbackQuery):
    loc_id = int(cq.data.split(":")[3])
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        await loc_repo.save_location(conn, {"active": 1}, loc_id)
        rows = await loc_repo.list_locations(conn, active_only=False)
    await cq.answer("Включено")
    await cq.message.edit_text("<b>Точки продаж</b>", reply_markup=adm_kb.location_list(rows))


async def start_location_form(msg, state, loc_id):
    await state.set_state(AdminLocation.waiting_value)
    await state.update_data(
        location_id=loc_id,
        steps=[s[0] for s in LOCATION_STEPS],
        prompts=[s[1] for s in LOCATION_STEPS],
        kinds=[s[2] for s in LOCATION_STEPS],
        step_index=0,
        data={},
    )
    header = "✏️ Редактирование точки" if loc_id is not None else "➕ Новая точка"
    await msg.answer(header + "\n\n" + LOCATION_STEPS[0][1])


@router.callback_query(AdminLocation.waiting_value, F.data == "adm:cancel")
async def cb_cancel(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer("Отменено")
    async with dbmod.db() as conn:
        rows = await loc_repo.list_locations(conn, active_only=False)
    await cq.message.edit_text("<b>Точки продаж</b>", reply_markup=adm_kb.location_list(rows))


@router.message(AdminLocation.waiting_value)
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
            value = "" if raw == "-" else raw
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
        await msg.answer(prompts[idx])
        return
    loc_id = data["location_id"]
    collected = data["data"]
    if loc_id is None:
        collected.setdefault("active", 1)
        collected.setdefault("sort", 0)
    async with dbmod.db() as conn:
        await loc_repo.save_location(conn, collected, loc_id)
        rows = await loc_repo.list_locations(conn, active_only=False)
    await state.clear()
    await msg.answer("✅ Сохранено.", reply_markup=adm_kb.location_list(rows))
