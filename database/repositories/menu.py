"""Меню: размеры, виды шаурмы, добавки, продукты (фри/напитки/другое).

Меню одно (общее). Колонка location_id осталась в таблицах как драфт
на будущее (несколько точек), сейчас не используется.
"""
TABLES = {
    "sizes": "sizes",
    "shawarmas": "shawarmas",
    "addons": "addons",
    "products": "products",
}


async def list_entity(conn, ent):
    """Все позиции раздела (активные и выключенные)."""
    cur = await conn.execute(f"SELECT * FROM {TABLES[ent]} ORDER BY sort, id")
    return await cur.fetchall()


async def get_entity(conn, ent, entity_id):
    cur = await conn.execute(f"SELECT * FROM {TABLES[ent]} WHERE id=?", (entity_id,))
    return await cur.fetchone()


async def save_entity(conn, ent, data, entity_id=None):
    table = TABLES[ent]
    if entity_id is not None:
        cols = ", ".join(f"{k}=?" for k in data)
        await conn.execute(f"UPDATE {table} SET {cols} WHERE id=?", list(data.values()) + [entity_id])
        return entity_id
    cols = ", ".join(data.keys())
    ph = ", ".join("?" for _ in data)
    cur = await conn.execute(f"INSERT INTO {table}({cols}) VALUES({ph})", list(data.values()))
    return cur.lastrowid


async def delete_entity(conn, ent, entity_id):
    await conn.execute(f"DELETE FROM {TABLES[ent]} WHERE id=?", (entity_id,))


async def set_active(conn, ent, entity_id, active):
    await conn.execute(f"UPDATE {TABLES[ent]} SET active=? WHERE id=?", (int(bool(active)), entity_id))


async def toggle_active(conn, ent, entity_id):
    """Переключить вкл/выкл. Возвращает новое значение active (или None)."""
    row = await get_entity(conn, ent, entity_id)
    if row is None:
        return None
    new_value = 0 if row["active"] else 1
    await set_active(conn, ent, entity_id, new_value)
    return new_value


async def list_sizes(conn):
    cur = await conn.execute("SELECT * FROM sizes WHERE active=1 ORDER BY sort, id")
    return await cur.fetchall()


async def get_size(conn, size_id):
    cur = await conn.execute("SELECT * FROM sizes WHERE id=?", (size_id,))
    return await cur.fetchone()


async def list_shawarmas(conn):
    cur = await conn.execute("SELECT * FROM shawarmas WHERE active=1 ORDER BY sort, id")
    return await cur.fetchall()


async def get_shawarma(conn, sh_id):
    cur = await conn.execute("SELECT * FROM shawarmas WHERE id=?", (sh_id,))
    return await cur.fetchone()


async def list_addons(conn):
    cur = await conn.execute("SELECT * FROM addons WHERE active=1 ORDER BY sort, id")
    return await cur.fetchall()


async def list_products(conn, category=None):
    sql = "SELECT * FROM products WHERE active=1"
    params = []
    if category:
        sql += " AND category=?"
        params.append(category)
    sql += " ORDER BY sort, id"
    cur = await conn.execute(sql, params)
    return await cur.fetchall()


async def get_product(conn, product_id):
    cur = await conn.execute("SELECT * FROM products WHERE id=?", (product_id,))
    return await cur.fetchone()


async def list_categories(conn):
    cur = await conn.execute("SELECT DISTINCT category FROM products WHERE active=1 ORDER BY category")
    return [r["category"] for r in await cur.fetchall()]
