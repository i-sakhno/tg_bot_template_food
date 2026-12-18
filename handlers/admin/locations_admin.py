"""Админ: управление точками продаж (только суперадмин).

ДРАФТ НА БУДУЩЕЕ (несколько точек): этот роутер сейчас НЕ подключён в bot.py.
Пока точка одна — раздел «Точки» скрыт из интерфейса.
"""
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

_LOC_FIELDS = ["name", "address", "stations", "working_hours"]


def _with_current(prompts, row):
    """Добавляет к подсказкам поля текущие значения из БД (при редактировании)."""
    out = []
    for field, prompt in zip(_LOC_FIELDS, prompts):
        v = row[field]
        cur = "—" if v in (None, "") else str(v)
        out.append(f"{prompt}\nСейчас: <b>{cur}</b>")
    return out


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
async def cb_loc_del_confirm(cq: CallbackQuery):
    loc_id = int(cq.data.split(":")[3])
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        loc = await loc_repo.get_location(conn, loc_id)
    if not loc:
        await cq.answer("Точка не найдена", show_alert=True)
        return
    await cq.answer()
    await cq.message.edit_text(
        f"🗑 <b>Удалить точку?</b>\n\n📍 <b>{loc['name']}</b>\n"
        "Если по точке есть заказы, она будет скрыта, а не удалена.",
        reply_markup=adm_kb.confirm_delete(
            yes_cb=f"adm:loc:delok:{loc_id}", no_cb="adm:locations"))


@router.callback_query(F.data.startswith("adm:loc:delok:"))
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
    prompts = [s[1] for s in LOCATION_STEPS]
    if loc_id is not None:
        async with dbmod.db() as conn:
            row = await loc_repo.get_location(conn, loc_id)
        if row is not None:
            prompts = _with_current(prompts, row)
    await state.set_state(AdminLocation.waiting_value)
    await state.update_data(
        location_id=loc_id,
        steps=[s[0] for s in LOCATION_STEPS],
        prompts=prompts,
        kinds=[s[2] for s in LOCATION_STEPS],
        step_index=0,
        fields={},
    )
    header = "✏️ Редактирование точки" if loc_id is not None else "➕ Новая точка"
    await msg.answer(header + "\n\n" + prompts[0], reply_markup=adm_kb.cancel_kb())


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
        await msg.answer(prompts[idx], reply_markup=adm_kb.cancel_kb())
        return
    loc_id = data["location_id"]
    collected = data["fields"]
    if loc_id is None:
        collected.setdefault("active", 1)
        collected.setdefault("sort", 0)
    async with dbmod.db() as conn:
        await loc_repo.save_location(conn, collected, loc_id)
        rows = await loc_repo.list_locations(conn, active_only=False)
    await state.clear()
    name = collected.get("name") or ""
    note = f"✅ Сохранено: «{name}»" if name else "✅ Сохранено."
    await msg.answer(f"{note}\n\n<b>Точки продаж</b>",
                     reply_markup=adm_kb.location_list(rows))
