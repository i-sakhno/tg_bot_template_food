"""Key-value хранилище (счётчики, служебные значения)."""


async def kv_get(conn, k, default=None):
    cur = await conn.execute("SELECT v FROM kv WHERE k=?", (k,))
    r = await cur.fetchone()
    return r["v"] if r else default


async def kv_set(conn, k, v):
    await conn.execute(
        "INSERT INTO kv(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
        (k, str(v)),
    )
