"""Админ: управление администраторами и инвайт-ссылки (только суперадмин)."""
import time

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

import config
from database import db as dbmod
from database.repositories import admins as admins_repo
from database.repositories import invites as invites_repo
from database.repositories import locations as loc_repo
from keyboards import admin as adm_kb
from services import auth
from states.states import AdminInvite

router = Router()


@router.callback_query(F.data == "adm:admins")
async def cb_admins(cq: CallbackQuery):
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        rows = await admins_repo.list_admins(conn)
    await cq.answer()
    await cq.message.edit_text("<b>Администраторы</b>", reply_markup=adm_kb.admins_list(rows))


@router.callback_query(F.data == "adm:inv")
async def cb_inv_link(cq: CallbackQuery):
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        locs = await loc_repo.list_locations(conn)
    await cq.answer()
    await cq.message.edit_text(
        "<b>Инвайт-ссылка</b>\nВыберите точку для нового администратора:",
        reply_markup=adm_kb.invite_locations(locs))


@router.callback_query(F.data.startswith("adm:invloc:"))
async def cb_invloc(cq: CallbackQuery):
    val = cq.data.split(":", 2)[2]
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        locs = await loc_repo.list_locations(conn)
        if val == "all":
            loc_ids = [r["id"] for r in locs]
        else:
            loc_ids = [int(val)]
        token = await invites_repo.create_invite(conn, cq.from_user.id, loc_ids, ttl_hours=24)
    me = await cq.bot.get_me()
    link = f"https://t.me/{me.username}?start=join_{token}"
    names = ", ".join(r["name"] for r in locs if r["id"] in loc_ids) or "все точки"
    await cq.answer()
    await cq.message.edit_text(
        f"🔗 <b>Ссылка-приглашение</b>\nТочки: {names}\n"
        "Действует 24 часа, одноразовая.\n\n"
        f"<code>{link}</code>\n\nОтправьте её будущему администратору.",
        reply_markup=adm_kb.ikb([[("← К админам", "adm:admins")]]))


@router.callback_query(F.data == "adm:admid")
async def cb_admin_by_id(cq: CallbackQuery, state: FSMContext):
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
    await cq.answer()
    await state.set_state(AdminInvite.waiting_value)
    await state.update_data(stage="await_user")
    await cq.message.answer(
        "👤 Введите Telegram ID (число) или @username нового администратора:")


@router.message(AdminInvite.waiting_value)
async def proc_admin_input(message: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("stage", "await_user") != "await_user":
        await message.answer("Выберите точку кнопкой выше или нажмите «Отмена».")
        return
    raw = (message.text or "").strip()
    user_id = None
    name = ""
    username = None
    if raw.startswith("@"):
        username = raw[1:]
        try:
            chat = await message.bot.get_chat("@" + username)
            user_id = chat.id
            name = getattr(chat, "full_name", "") or ""
        except Exception:  # noqa: BLE001
            await message.answer("Не удалось найти пользователя по этому @username. "
                                 "Введите числовой Telegram ID:")
            return
    else:
        digits = raw.replace(" ", "")
        if not digits.isdigit():
            await message.answer("Введите числовой Telegram ID или @username:")
            return
        user_id = int(digits)
    await state.update_data(stage="await_location", cand_user_id=user_id,
                            cand_name=name, cand_username=username)
    async with dbmod.db() as conn:
        locs = await loc_repo.list_locations(conn)
    await message.answer(
        f"Пользователь: <b>{name or username or user_id}</b> (ID {user_id})\n"
        "Выберите точку, к которой привязать администратора:",
        reply_markup=adm_kb.invite_user_locations(locs))


@router.callback_query(AdminInvite.waiting_value, F.data.startswith("adm:invu:"))
async def cb_adm_invu(cq: CallbackQuery, state: FSMContext):
    val = cq.data.split(":", 2)[2]
    data = await state.get_data()
    uid = data.get("cand_user_id")
    if not uid:
        await cq.answer("Сначала введите ID/@username", show_alert=True)
        return
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        if val == "all":
            locs = await loc_repo.list_locations(conn)
            loc_ids = [r["id"] for r in locs]
        else:
            loc_ids = [int(val)]
        await admins_repo.add_admin(
            conn, uid, name=data.get("cand_name", ""),
            username=data.get("cand_username"), is_superadmin=0, location_ids=loc_ids)
        rows = await admins_repo.list_admins(conn)
    await state.clear()
    await cq.answer("Админ добавлен")
    await cq.message.edit_text("<b>Администраторы</b>\n✅ Добавлен.",
                               reply_markup=adm_kb.admins_list(rows))


@router.callback_query(AdminInvite.waiting_value, F.data == "adm:cancel")
async def cb_admin_cancel(cq: CallbackQuery, state: FSMContext):
    await state.clear()
    await cq.answer("Отменено")
    async with dbmod.db() as conn:
        rows = await admins_repo.list_admins(conn)
    await cq.message.edit_text("<b>Администраторы</b>", reply_markup=adm_kb.admins_list(rows))


async def _render_admin_card(conn, uid):
    """Текст и клавиатура карточки администратора (или None, None)."""
    row = await admins_repo.get_admin(conn, uid)
    if not row:
        return None, None
    loc_ids = set(await admins_repo.admin_location_ids(conn, uid))
    locs = await loc_repo.list_locations(conn, active_only=False)
    is_super = bool(row["is_superadmin"])
    if is_super:
        role = "👑 Суперадмин"
        loc_line = "все точки"
    else:
        role = "👤 Администратор"
        loc_line = (", ".join(r["name"] for r in locs if r["id"] in loc_ids)
                    or "— (точки не привязаны)")
    username = f"@{row['username']}" if row["username"] else "—"
    created = (time.strftime("%d.%m.%Y %H:%M", time.localtime(row["created_at"]))
               if row["created_at"] else "—")
    text = (
        f"<b>Администратор</b>\n"
        f"Имя: <b>{row['name'] or '—'}</b>\n"
        f"Username: {username}\n"
        f"Telegram ID: <code>{row['user_id']}</code>\n"
        f"Роль: {role}\n"
        f"Точки: {loc_line}\n"
        f"Добавлен: {created}"
    )
    return text, adm_kb.admin_card(uid)


@router.callback_query(F.data.startswith("adm:adminfo:"))
async def cb_admin_info(cq: CallbackQuery):
    uid = int(cq.data.split(":")[2])
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        text, markup = await _render_admin_card(conn, uid)
    if text is None:
        await cq.answer("Админ не найден", show_alert=True)
        return
    await cq.answer()
    await cq.message.edit_text(text, reply_markup=markup)


@router.callback_query(F.data.startswith("adm:admdel:"))
async def cb_adm_del_confirm(cq: CallbackQuery):
    uid = int(cq.data.split(":")[2])
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        if uid == cq.from_user.id:
            await cq.answer("Нельзя удалить себя", show_alert=True)
            return
        if uid in config.ADMIN_IDS:
            await cq.answer("Этот суперадмин задан в .env (ADMIN_IDS)", show_alert=True)
            return
        row = await admins_repo.get_admin(conn, uid)
    if not row:
        await cq.answer("Админ не найден", show_alert=True)
        return
    name = row["name"] or row["username"] or str(uid)
    await cq.answer()
    await cq.message.edit_text(
        f"🗑 <b>Удалить администратора?</b>\n\n"
        f"👤 <b>{name}</b>\nTelegram ID: <code>{uid}</code>\n\n"
        "После удаления он потеряет доступ к боту.",
        reply_markup=adm_kb.confirm_delete(
            yes_cb=f"adm:admdelok:{uid}", no_cb=f"adm:adminfo:{uid}"))


@router.callback_query(F.data.startswith("adm:admdelok:"))
async def cb_adm_del(cq: CallbackQuery):
    uid = int(cq.data.split(":")[2])
    async with dbmod.db() as conn:
        if not await auth.is_superadmin(conn, cq.from_user.id):
            await cq.answer("Только для суперадмина", show_alert=True)
            return
        if uid == cq.from_user.id:
            await cq.answer("Нельзя удалить себя", show_alert=True)
            return
        if uid in config.ADMIN_IDS:
            await cq.answer("Этот суперадмин задан в .env (ADMIN_IDS)", show_alert=True)
            return
        await admins_repo.deactivate_admin(conn, uid)
        rows = await admins_repo.list_admins(conn)
    await cq.answer("Удалён")
    await cq.message.edit_text("<b>Администраторы</b>\n✅ Удалён.",
                               reply_markup=adm_kb.admins_list(rows))
