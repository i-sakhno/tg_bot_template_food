"""Меню: размеры, виды шаурмы, добавки, продукты (фри/напитки/другое).

`location_id IS NULL` у позиции — общая для всех точек.
Иначе позиция относится к конкретной точке.
"""
TABLES = {
    "sizes": "sizes",
    "shawarmas": "shawarmas",
    "addons": "addons",
    "products": "products",
}


def _loc_filter(location_id, with_common):
    """(sql_condition, params) для фильтра по точке.

    with_common=False → строгий скоуп (админка): только NULL или только точка.
    with_common=True  → клиент: общие позиции + позиции точки.
    """
    if location_id is None:
        return "location_id IS NULL", []
    if with_common:
        return "(location_id IS NULL OR location_id=?)", [location_id]
    return "location_id=?", [location_id]


# --- общие операции для админки ---

async def list_entity(conn, ent, location_id=None):
    """Позиции выбранного скоупа: None — общее меню, int — точка."""
    cond, params = _loc_filter(location_id, with_common=False)
    cur = await conn.execute(
        f"SELECT * FROM {TABLES[ent]} WHERE {cond} ORDER BY sort, id", params)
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


# --- выборки для клиентской части (только активные позиции точки) ---

async def list_sizes(conn, location_id=None):
    cond, params = _loc_filter(location_id, with_common=True)
    cur = await conn.execute(
        f"SELECT * FROM sizes WHERE active=1 AND {cond} ORDER BY sort, id", params)
    return await cur.fetchall()


async def get_size(conn, size_id):
    cur = await conn.execute("SELECT * FROM sizes WHERE id=?", (size_id,))
    return await cur.fetchone()


async def list_shawarmas(conn, location_id=None):
    cond, params = _loc_filter(location_id, with_common=True)
    cur = await conn.execute(
        f"SELECT * FROM shawarmas WHERE active=1 AND {cond} ORDER BY sort, id", params)
    return await cur.fetchall()


async def get_shawarma(conn, sh_id):
    cur = await conn.execute("SELECT * FROM shawarmas WHERE id=?", (sh_id,))
    return await cur.fetchone()


async def list_addons(conn, location_id=None):
    cond, params = _loc_filter(location_id, with_common=True)
    cur = await conn.execute(
        f"SELECT * FROM addons WHERE active=1 AND {cond} ORDER BY sort, id", params)
    return await cur.fetchall()


async def list_products(conn, category=None, location_id=None):
    cond, params = _loc_filter(location_id, with_common=True)
    sql = f"SELECT * FROM products WHERE active=1 AND {cond}"
    if category:
        sql += " AND category=?"
        params = params + [category]
    sql += " ORDER BY sort, id"
    cur = await conn.execute(sql, params)
    return await cur.fetchall()


async def get_product(conn, product_id):
    cur = await conn.execute("SELECT * FROM products WHERE id=?", (product_id,))
    return await cur.fetchone()


async def list_categories(conn, location_id=None):
    cond, params = _loc_filter(location_id, with_common=True)
    cur = await conn.execute(
        f"SELECT DISTINCT category FROM products WHERE active=1 AND {cond}", params)
    return [r["category"] for r in await cur.fetchall()]
