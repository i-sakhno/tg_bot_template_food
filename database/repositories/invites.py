"""Инвайт-токены для добавления администраторов через ссылку."""
import json
import secrets
import time


async def create_invite(conn, created_by, location_ids=(), is_superadmin=0, ttl_hours=24):
    token = secrets.token_urlsafe(12)
    expires_at = time.time() + ttl_hours * 3600
    await conn.execute(
        "INSERT INTO invite_tokens(token, created_by, location_ids, is_superadmin, expires_at) "
        "VALUES(?,?,?,?,?)",
        (token, created_by, json.dumps(list(location_ids)), int(bool(is_superadmin)), expires_at))
    return token


async def get_invite(conn, token):
    cur = await conn.execute("SELECT * FROM invite_tokens WHERE token=?", (token,))
    return await cur.fetchone()


def is_invite_valid(row, now=None):
    """Проверка: токен существует, не использован и не истёк."""
    if not row:
        return False
    now = time.time() if now is None else now
    return row["used_by"] is None and float(row["expires_at"]) > now


async def mark_used(conn, token, user_id):
    await conn.execute(
        "UPDATE invite_tokens SET used_by=?, used_at=? WHERE token=?",
        (user_id, time.time(), token))
