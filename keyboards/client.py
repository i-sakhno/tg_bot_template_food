"""Клавиатуры клиентской части."""
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove

from . import ikb
from services.pricing import money


def main_menu(is_admin=False, location_name=None):
    rows = []
    if location_name:
        rows.append([(f"📍 {location_name}", "choose_loc")])
    rows.append([("🍽 Меню", "menu")])
    rows.append([("🛒 Корзина", "cart"), ("📋 Мои заказы", "orders")])
    rows.append([("⏱ Сколько ждать?", "wait")])
    if is_admin:
        rows.append([("🛠 Очередь заказов", "adm:list")])
    return ikb(rows)


def locations_kb(rows):
    kb = [[(f"📍 {r['name']}" + (f" · {r['address']}" if r["address"] else ""),
            f"setloc:{r['id']}")] for r in rows]
    return ikb(kb)


def categories_kb(category_codes):
    labels = {"fries": "🍟 Картофель фри", "drink": "🥤 Напитки", "other": "🍴 Другое"}
    rows = [("🥙 Шаурма", "cat:shawarma")]
    for c in category_codes:
        if c in labels:
            rows.append((labels[c], f"cat:{c}"))
    rows.append(("← Назад", "home"))
    return ikb([[r] for r in rows])


def sizes(rows):
    kb = [[(f"{r['name']} — {money(r['price'])}", f"sz:{r['id']}")] for r in rows]
    kb.append([("← Назад", "menu")])
    return ikb(kb)


def shawarmas(rows, size_price):
    kb = [[(f"{r['name']} — {money(size_price + r['price_surcharge'])}", f"sh:{r['id']}"),
           ("ℹ️", f"shinfo:{r['id']}")] for r in rows]
    kb.append([("← Другой размер", "cat:shawarma")])
    return ikb(kb)


def addons(rows, chosen):
    kb = [[(f"{'✅ ' if r['id'] in chosen else '＋ '}{r['name']} — {money(r['price'])}",
            f"ad:{r['id']}")] for r in rows]
    kb.append([("Готово", "ad_ok"), ("← Назад", "cat:shawarma")])
    return ikb(kb)


def products(rows):
    kb = [[(f"{r['name']} — {money(r['price'])}", f"prod:{r['id']}")] for r in rows]
    kb.append([("← Назад", "menu")])
    return ikb(kb)


def cart(has_items):
    if not has_items:
        return ikb([[("🍽 В меню", "menu")], [("← Назад", "home")]])
    return ikb([
        [("✅ Оформить заказ", "checkout")],
        [("🍽 Добавить ещё", "menu")],
        [("🗑 Очистить", "clear"), ("← Назад", "home")],
    ])


def after_add():
    return ikb([
        [("🛒 В корзину", "cart")],
        [("🍽 Добавить ещё", "menu")],
    ])


def confirm_kb():
    return ikb([
        [("✅ Подтвердить", "confirm")],
        [("❌ Отмена", "cancel_checkout")],
    ])


def order_done():
    return ikb([
        [("📋 Мои заказы", "orders")],
        [("← Главное меню", "home")],
    ])


def back_menu():
    return ikb([[("🍽 Меню", "menu")], [("← Назад", "home")]])


def contact_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Поделиться номером", request_contact=True)],
            [KeyboardButton(text="❌ Отмена")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def remove_kb():
    """Убирает reply-клавиатуру (например, кнопку «Поделиться номером»)."""
    return ReplyKeyboardRemove()
