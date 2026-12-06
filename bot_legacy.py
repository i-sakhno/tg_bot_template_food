#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Шаурма-бот: меню, корзина, заказ, очередь и прогноз времени ожидания.

Только стандартная библиотека Python 3.9+ — запускается на Raspberry Pi без установки пакетов.
Хранение: SQLite. Транспорт: Telegram Bot API (long polling).

Запуск:  BOT_TOKEN=123:abc ADMIN_IDS=111,222 python3 bot.py
"""

import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

# ----------------------------------------------------------------------------- конфиг

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}
DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "shawarma.db"))
STATIONS = int(os.environ.get("STATIONS", "2"))       # сколько шаурмы делают одновременно
OVERHEAD = int(os.environ.get("OVERHEAD", "60"))      # секунд на упаковку/выдачу одного заказа
CURRENCY = os.environ.get("CURRENCY", "BYN")
SHOP_NAME = os.environ.get("SHOP_NAME", "Шаурма у шефа")

# ----------------------------------------------------------------------------- меню
# (код, название, надбавка к цене, добавка к времени готовки в секундах)

SIZES = [
    ("small",  "Маленькая · 250 г", 9.50,  180),
    ("medium", "Средняя · 350 г",  12.50,  240),
    ("large",  "Большая · 480 г",  15.50,  300),
]

TYPES = [
    ("classic", "Классическая от шефа", 0.00,  0),
    ("mexican", "Мексиканская",         1.50, 30),
    ("spicy",   "Острая",               0.50, 20),
    ("cheese",  "Сырная",               2.00, 30),
    ("veg",     "Вегетарианская",       1.00, 20),
]

ADDONS = [
    ("dcheese", "Двойной сыр",     2.00,  20),
    ("jalap",   "Халапеньо",       1.50,  10),
    ("dmeat",   "Двойное мясо",    4.00,  40),
    ("sauce",   "Соус чесночный",  1.00,   5),
    ("fries",   "Картофель фри",   3.50, 180),
    ("drink",   "Напиток 0.5",     2.50,  10),
]

S = {c: (n, p, t) for c, n, p, t in SIZES}
T = {c: (n, p, t) for c, n, p, t in TYPES}
A = {c: (n, p, t) for c, n, p, t in ADDONS}

STATUS = {
    "new":      "🕐 в очереди",
    "cooking":  "🔥 готовится",
    "ready":    "✅ готов, забирайте",
    "done":     "✔️ выдан",
    "canceled": "✖️ отменён",
}
ACTIVE = ("new", "cooking")

# ----------------------------------------------------------------------------- утилиты

def money(x):
    return f"{x:.2f} {CURRENCY}"


def fmt_time(seconds):
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return "меньше минуты"
    m = int(round(seconds / 60.0))
    if m < 60:
        return f"~{m} мин"
    return f"~{m // 60} ч {m % 60:02d} мин"


def item_price(it):
    p = S[it["size"]][1] + T[it["type"]][1]
    p += sum(A[a][1] for a in it["addons"])
    return p * it.get("qty", 1)


def item_work(it):
    w = S[it["size"]][2] + T[it["type"]][2]
    w += sum(A[a][2] for a in it["addons"])
    return w * it.get("qty", 1)


def item_name(it):
    parts = [S[it["size"]][0].split(" · ")[0], T[it["type"]][0]]
    name = " · ".join(parts)
    if it["addons"]:
        name += " + " + ", ".join(A[a][0].lower() for a in it["addons"])
    if it.get("qty", 1) > 1:
        name += f" ×{it['qty']}"
    return name


def order_price(items):
    return sum(item_price(i) for i in items)


def order_work(items):
    return sum(item_work(i) for i in items) + OVERHEAD

# ----------------------------------------------------------------------------- база

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    with db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                items TEXT NOT NULL,
                total REAL NOT NULL,
                work INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'new',
                created_at REAL NOT NULL,
                started_at REAL,
                ready_at REAL
            );
            CREATE TABLE IF NOT EXISTS carts (
                user_id INTEGER PRIMARY KEY,
                items TEXT NOT NULL DEFAULT '[]',
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS session (
                user_id INTEGER PRIMARY KEY,
                size TEXT, type TEXT, addons TEXT NOT NULL DEFAULT '[]',
                msg_id INTEGER, updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
            CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status, created_at);
            """
        )


def kv_get(c, k, default=None):
    r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default


def kv_set(c, k, v):
    c.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def cart_get(c, user_id):
    r = c.execute("SELECT items FROM carts WHERE user_id=?", (user_id,)).fetchone()
    return json.loads(r["items"]) if r else []


def cart_set(c, user_id, items):
    c.execute(
        "INSERT INTO carts(user_id,items,updated_at) VALUES(?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET items=excluded.items, updated_at=excluded.updated_at",
        (user_id, json.dumps(items, ensure_ascii=False), time.time()),
    )


def sess_get(c, user_id):
    r = c.execute("SELECT * FROM session WHERE user_id=?", (user_id,)).fetchone()
    return dict(r) if r else None


def sess_clear(c, user_id):
    c.execute("DELETE FROM session WHERE user_id=?", (user_id,))


def next_code(c, now):
    day = time.strftime("%y%m%d", time.localtime(now))
    key = "seq:" + day
    n = int(kv_get(c, key, "0")) + 1
    kv_set(c, key, n)
    return f"{n:03d}"

# ----------------------------------------------------------------------------- очередь

def remaining(o, now):
    """Сколько секунд работы ещё осталось у заказа."""
    if o["status"] == "cooking":
        elapsed = now - (o["started_at"] or now)
        return max(45.0, o["work"] - elapsed)
    return float(o["work"])


def schedule(c, now, extra_work=None):
    """
    Симуляция цеха: STATIONS параллельных мест, FIFO по времени создания.
    Возвращает (eta_new, position_new, finish_by_order_id) для «ещё одного» заказа
    с работой extra_work (или без него, если extra_work is None).
    """
    rows = c.execute(
        "SELECT * FROM orders WHERE status IN ('new','cooking') ORDER BY created_at ASC, id ASC"
    ).fetchall()

    free = [now] * max(1, STATIONS)
    finish = {}
    for o in rows:
        start = max(now, min(free))
        i = free.index(min(free))
        end = start + remaining(o, now)
        free[i] = end
        finish[o["id"]] = end

    position = len(rows) + 1
    eta = None
    if extra_work is not None:
        start = max(now, min(free))
        i = free.index(min(free))
        end = start + float(extra_work)
        free[i] = end
        eta = end - now
    return eta, position, finish

# ----------------------------------------------------------------------------- Telegram

class HTTPTransport:
    def __init__(self, token):
        self.token = token
        self.base = f"https://api.telegram.org/bot{token}/"

    def api(self, method, **params):
        data = urllib.parse.urlencode({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
                                       for k, v in params.items() if v is not None}).encode()
        req = urllib.request.Request(self.base + method, data=data)
        try:
            with urllib.request.urlopen(req, timeout=35) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return json.loads(e.read().decode() or "{}")
        except Exception as e:  # сеть, таймаут
            return {"ok": False, "description": str(e)}


class Bot:
    def __init__(self, tg):
        self.tg = tg

    # --- низкоуровневое
    def send(self, chat_id, text, kb=None):
        return self.tg.api("sendMessage", chat_id=chat_id, text=text,
                           parse_mode="HTML", reply_markup=kb)

    def edit(self, chat_id, msg_id, text, kb=None):
        return self.tg.api("editMessageText", chat_id=chat_id, message_id=msg_id,
                           text=text, parse_mode="HTML", reply_markup=kb)

    def answer(self, cb_id, text=None, alert=False):
        return self.tg.api("answerCallbackQuery", callback_query_id=cb_id, text=text, show_alert=alert)

    # --- клавиатуры
    @staticmethod
    def kb(rows):
        return {"inline_keyboard": [[dict(text=t, callback_data=d) for t, d in row] for row in rows]}

    def main_menu(self):
        return self.kb([
            [("🍽 Меню", "menu")],
            [("🛒 Корзина", "cart"), ("📋 Мои заказы", "orders")],
            [("⏱ Сколько ждать?", "wait")],
        ])

    # --- экраны
    def screen_start(self, chat_id):
        text = (f"<b>{SHOP_NAME}</b> 🥙\n\n"
                "Собираем шаурму на гриле. Заказ занимает пару минут — "
                "после оформления сразу покажем номер и время ожидания.")
        self.send(chat_id, text, self.main_menu())

    def screen_sizes(self, chat_id):
        rows = [[(f"{n} — {money(p)}", f"sz:{c}")] for c, n, p, t in SIZES]
        rows.append([("← Назад", "home")])
        self.send(chat_id, "<b>Выберите размер</b>", self.kb(rows))

    def screen_types(self, chat_id, size):
        rows = [[(f"{n} — {money(S[size][1] + p)}", f"tp:{c}")] for c, n, p, t in TYPES]
        rows.append([("← Другой размер", "menu")])
        self.send(chat_id, f"<b>{S[size][0]}</b>\n\n<b>Какая шаурма?</b>", self.kb(rows))

    def screen_addons(self, chat_id, size, typ, chosen, msg_id=None):
        base = S[size][1] + T[typ][1]
        rows = []
        for c, n, p, t in ADDONS:
            mark = "✅ " if c in chosen else "＋ "
            rows.append([(f"{mark}{n} — {money(p)}", f"ad:{c}")])
        total = base + sum(A[a][1] for a in chosen)
        rows.append([("Готово", "ad_ok")])
        text = (f"<b>{S[size][0].split(' · ')[0]} · {T[typ][0]}</b>\n"
                f"Итого: <b>{money(total)}</b>\n\n<b>Добавки</b> — можно несколько:")
        if msg_id:
            self.edit(chat_id, msg_id, text, self.kb(rows))
        else:
            self.send(chat_id, text, self.kb(rows))

    def screen_cart(self, chat_id, user_id, msg_id=None):
        with db() as c:
            items = cart_get(c, user_id)
        if not items:
            text = "🛒 Корзина пуста.\n\nЗагляните в меню — соберём шаурму."
            kb = self.kb([[("🍽 В меню", "menu")], [("← Меню", "home")]])
        else:
            lines, total = [], 0.0
            for i, it in enumerate(items, 1):
                lines.append(f"{i}. {item_name(it)} — {money(item_price(it))}")
                total += item_price(it)
            text = ("🛒 <b>Ваш заказ</b>\n\n" + "\n".join(lines) +
                    f"\n\nИтого: <b>{money(total)}</b>")
            kb = self.kb([
                [("✅ Оформить заказ", "checkout")],
                [("🍽 Добавить ещё", "menu")],
                [("🗑 Очистить", "clear"), ("← Меню", "home")],
            ])
        if msg_id:
            self.edit(chat_id, msg_id, text, kb)
        else:
            self.send(chat_id, text, kb)

    def screen_wait(self, chat_id):
        with db() as c:
            now = time.time()
            eta, pos, _ = schedule(c, now, extra_work=420)
            rows = c.execute("SELECT COUNT(*) n FROM orders WHERE status IN ('new','cooking')").fetchone()["n"]
        text = (f"⏱ Сейчас в очереди: <b>{rows}</b> "
                f"{'заказ' if rows == 1 else 'заказа' if 2 <= rows <= 4 else 'заказов'}.\n"
                f"Новый заказ будет готов {fmt_time(eta)}.")
        self.send(chat_id, text, self.kb([[("🍽 Меню", "menu")], [("← Меню", "home")]]))

    def screen_orders(self, chat_id, user_id):
        with db() as c:
            now = time.time()
            rows = c.execute(
                "SELECT * FROM orders WHERE user_id=? AND created_at > ? ORDER BY id DESC LIMIT 10",
                (user_id, now - 86400 * 3),
            ).fetchall()
            finish = schedule(c, now)[2]
        if not rows:
            return self.send(chat_id, "У вас пока нет заказов за последние дни.",
                             self.kb([[("🍽 В меню", "menu")], [("← Меню", "home")]]))
        out = ["📋 <b>Мои заказы</b>\n"]
        for o in rows:
            items = json.loads(o["items"])
            status = STATUS.get(o["status"], o["status"])
            extra = ""
            if o["status"] in ACTIVE:
                left = finish.get(o["id"], now + o["work"]) - now
                extra = f", {fmt_time(left)}"
            out.append(f"<b>#{o['code']}</b> — {status}{extra}\n"
                       f"{', '.join(item_name(i) for i in items)}\n{money(o['total'])}")
        self.send(chat_id, "\n\n".join(out), self.kb([[("🍽 В меню", "menu")], [("← Меню", "home")]]))

    def screen_admin(self, chat_id):
        with db() as c:
            now = time.time()
            rows = c.execute("SELECT * FROM orders WHERE status IN ('new','cooking') ORDER BY created_at").fetchall()
            _, _, finish = schedule(c, now)
        if not rows:
            return self.send(chat_id, "Очередь пуста ✅", self.kb([[("🔄 Обновить", "adm:list")]]))
        lines = [f"<b>Очередь: {len(rows)}</b> · мест: {STATIONS}\n"]
        kb_rows = []
        for o in rows:
            items = json.loads(o["items"])
            left = fmt_time(finish[o["id"]] - now)
            lines.append(f"<b>#{o['code']}</b> {STATUS[o['status']]} · {left}\n"
                         f"{'; '.join(item_name(i) for i in items)} · {money(o['total'])}")
            if o["status"] == "new":
                kb_rows.append([(f"#{o['code']} взять в работу", f"adm:start:{o['id']}")])
            else:
                kb_rows.append([(f"#{o['code']} готово", f"adm:ready:{o['id']}")])
        kb_rows.append([("🔄 Обновить", "adm:list")])
        self.send(chat_id, "\n\n".join(lines), self.kb(kb_rows))

    # --- создание заказа
    def place_order(self, chat_id, user_id, username, msg_id=None):
        with db() as c:
            items = cart_get(c, user_id)
            if not items:
                return self.edit(chat_id, msg_id, "Корзина пуста — начнём с меню?",
                                 self.kb([[("🍽 Меню", "menu")]]))
            now = time.time()
            work = order_work(items)
            total = order_price(items)
            eta, pos, _ = schedule(c, now, extra_work=work)
            code = next_code(c, now)
            cur = c.execute(
                "INSERT INTO orders(code,user_id,username,items,total,work,status,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (code, user_id, username, json.dumps(items, ensure_ascii=False), total, int(work), "new", now),
            )
            order_id = cur.lastrowid
            cart_set(c, user_id, [])
            sess_clear(c, user_id)
            ready_at = now + eta
        text = (f"✅ <b>Заказ #{code} принят</b>\n\n"
                f"{'; '.join(item_name(i) for i in items)}\n"
                f"Сумма: <b>{money(total)}</b>\n\n"
                f"📍 Вы <b>{pos}-й</b> в очереди\n"
                f"⏱ Готовность примерно {fmt_time(eta)}\n"
                f"🕒 Ориентировочно в {time.strftime('%H:%M', time.localtime(ready_at))}\n\n"
                f"Оплата на кассе. Мы напишем, когда будет готово.")
        self.edit(chat_id, msg_id, text, self.kb([[("📋 Мои заказы", "orders")], [("← Меню", "home")]]))

    # --- источник обновлений
    def handle_message(self, m):
        chat_id = m["chat"]["id"]
        user = m.get("from", {})
        user_id = user.get("id")
        text = (m.get("text") or "").strip()
        with db() as c:
            if text.startswith("/start"):
                return self.screen_start(chat_id)
            if text == "/admin":
                if user_id in ADMIN_IDS:
                    return self.screen_admin(chat_id)
                return self.send(chat_id, "Команда только для персонала.")
            if text == "/wait":
                return self.screen_wait(chat_id)
            if text == "/cart":
                return self.screen_cart(chat_id, user_id)
            if text == "/menu":
                return self.screen_sizes(chat_id)
            self.screen_start(chat_id)

    def handle_callback(self, q):
        data = q["data"]
        msg = q["message"]
        chat_id = msg["chat"]["id"]
        msg_id = msg["message_id"]
        user_id = q["from"]["id"]
        username = q["from"].get("username")

        if data == "home" or data == "menu":
            self.answer(q["id"])
            if data == "home":
                return self.edit(chat_id, msg_id, "Главное меню", self.main_menu())
            return self.screen_sizes(chat_id)

        if data == "wait":
            self.answer(q["id"])
            return self.screen_wait(chat_id)

        if data == "orders":
            self.answer(q["id"])
            return self.screen_orders(chat_id, user_id)

        if data == "cart":
            self.answer(q["id"])
            return self.screen_cart(chat_id, user_id, msg_id)

        if data == "clear":
            with db() as c:
                cart_set(c, user_id, [])
            self.answer(q["id"], "Корзина очищена")
            return self.screen_cart(chat_id, user_id, msg_id)

        if data.startswith("sz:"):
            size = data[3:]
            with db() as c:
                c.execute("INSERT INTO session(user_id,size,type,addons,msg_id,updated_at) VALUES(?,?,?,?,?,?) "
                          "ON CONFLICT(user_id) DO UPDATE SET size=excluded.size, type=NULL, addons='[]', "
                          "msg_id=excluded.msg_id, updated_at=excluded.updated_at",
                          (user_id, size, None, "[]", msg_id, time.time()))
            self.answer(q["id"], S[size][0])
            return self.edit(chat_id, msg_id, "Выберите размер", self.kb(
                [[(f"{n} — {money(p)}", f"sz:{c}")] for c, n, p, t in SIZES] + [[("← Назад", "home")]]))

        if data.startswith("tp:"):
            typ = data[3:]
            with db() as c:
                s = sess_get(c, user_id)
                if not s or not s["size"]:
                    self.answer(q["id"], "Начните с размера", alert=True)
                    return self.screen_sizes(chat_id)
                c.execute("UPDATE session SET type=?, addons='[]', updated_at=? WHERE user_id=?",
                          (typ, time.time(), user_id))
                size = s["size"]
            self.answer(q["id"], T[typ][0])
            return self.screen_addons(chat_id, size, typ, [], msg_id)

        if data.startswith("ad:"):
            addon = data[3:]
            with db() as c:
                s = sess_get(c, user_id)
                if not s or not s["type"]:
                    self.answer(q["id"], "Начните заказ заново", alert=True)
                    return
                chosen = json.loads(s["addons"] or "[]")
                if addon in chosen:
                    chosen.remove(addon)
                else:
                    chosen.append(addon)
                c.execute("UPDATE session SET addons=?, updated_at=? WHERE user_id=?",
                          (json.dumps(chosen), time.time(), user_id))
                size, typ = s["size"], s["type"]
            self.answer(q["id"])
            return self.screen_addons(chat_id, size, typ, chosen, msg_id)

        if data == "ad_ok":
            with db() as c:
                s = sess_get(c, user_id)
                if not s or not s["type"]:
                    self.answer(q["id"], "Начните заказ заново", alert=True)
                    return
                items = cart_get(c, user_id)
                items.append({"size": s["size"], "type": s["type"],
                              "addons": json.loads(s["addons"] or "[]"), "qty": 1})
                cart_set(c, user_id, items)
                total = order_price(items)
                n = len(items)
                sess_clear(c, user_id)
            self.answer(q["id"], "Добавлено 🥙")
            return self.edit(chat_id, msg_id,
                             f"✅ Добавлено в корзину.\n\nПозиций: <b>{n}</b>\nИтого: <b>{money(total)}</b>",
                             self.kb([[("🛒 Перейти в корзину", "cart")], [("🍽 Добавить ещё", "menu")]]))

        if data == "checkout":
            self.answer(q["id"])
            return self.place_order(chat_id, user_id, username, msg_id)

        if data.startswith("adm:"):
            if user_id not in ADMIN_IDS:
                return self.answer(q["id"], "Только для персонала", alert=True)
            parts = data.split(":")
            if parts[1] == "list":
                self.answer(q["id"])
                return self.screen_admin(chat_id)
            order_id = int(parts[2])
            with db() as c:
                o = c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
                if not o:
                    return self.answer(q["id"], "Заказ не найден", alert=True)
                now = time.time()
                if parts[1] == "start":
                    c.execute("UPDATE orders SET status='cooking', started_at=? WHERE id=?", (now, order_id))
                    user_text = f"🔥 Заказ <b>#{o['code']}</b> готовится!"
                else:
                    c.execute("UPDATE orders SET status='ready', ready_at=? WHERE id=?", (now, order_id))
                    user_text = (f"✅ Заказ <b>#{o['code']}</b> готов!\n\n"
                                 f"Забирайте на кассе. Сумма: {money(o['total'])}")
            self.answer(q["id"], "Обновлено")
            try:
                self.send(o["user_id"], user_text)
            except Exception:
                pass
            return self.screen_admin(chat_id)

        self.answer(q["id"])

    def handle_update(self, u):
        if "message" in u:
            self.handle_message(u["message"])
        elif "callback_query" in u:
            self.handle_callback(u["callback_query"])


def poll(bot, transport):
    with db() as c:
        offset = int(kv_get(c, "offset", "0"))
    while True:
        r = transport.api("getUpdates", offset=offset, timeout=30,
                          allowed_updates=["message", "callback_query"])
        if not r.get("ok"):
            time.sleep(3)
            continue
        for u in r.get("result", []):
            offset = u["update_id"] + 1
            try:
                bot.handle_update(u)
            except Exception as e:
                print("handler error:", e, flush=True)
        if r.get("result"):
            with db() as c:
                kv_set(c, "offset", offset)


def main():
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN не задан")
    init_db()
    bot = Bot(HTTPTransport(BOT_TOKEN))
    print(f"{SHOP_NAME}: бот запущен, мест на гриле: {STATIONS}", flush=True)
    poll(bot, bot.tg)


if __name__ == "__main__":
    main()
