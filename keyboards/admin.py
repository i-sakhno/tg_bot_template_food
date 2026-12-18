"""Клавиатуры админской части."""
from . import ikb
from services.pricing import money


def new_order(order_id, code):
    """Кнопки под уведомлением о новом заказе — действие в один тап."""
    return ikb([
        [(f"🔥 Взять #{code} в работу", f"adm:start:{order_id}")],
        [("📋 Очередь заказов", "adm:list")],
    ])


def queue_nav(is_superadmin=False):
    rows = [
        [("🔄 Обновить", "adm:list")],
        [("📝 Меню", "adm:menu")],
        [("📞 Заказ по телефону", "adm:phone")],
        [("🏪 Заказ офлайн", "adm:offline")],
        [("📊 Закрыть рабочий день", "adm:closeday")],
    ]
    if is_superadmin:
        rows.append([("👥 Админы", "adm:admins")])
    return rows


def eta_picker(order_id):
    """Сетка кнопок 3×2: через сколько минут заказ будет готов (выбирает мастер)."""
    return ikb([
        [(f"{m} мин", f"adm:eta:{order_id}:{m}") for m in (5, 10, 15)],
        [(f"{m} мин", f"adm:eta:{order_id}:{m}") for m in (20, 25, 30)],
        [("← Назад к очереди", "adm:list")],
    ])


# --- меню (скоуп: common или id точки) ---

def menu_scopes(locations, include_common=True):
    kb = []
    if include_common:
        kb.append([("🌐 Общее меню (все точки)", "adm:m:common")])
    for r in locations:
        kb.append([(f"📍 {r['name']}", f"adm:m:{r['id']}")])
    kb.append([("← К очереди", "adm:list")])
    return ikb(kb)


def menu_entities():
    return ikb([
        [("📏 Размеры", "adm:ent:sizes")],
        [("🥙 Виды шаурмы", "adm:ent:shawarmas")],
        [("➕ Добавки", "adm:ent:addons")],
        [("🍟 Напитки и фри", "adm:ent:products")],
        [("← К очереди", "adm:list")],
    ])


def entity_list(rows, ent):
    kb = []
    for r in rows:
        on = bool(r["active"])
        mark = "" if on else "🚫 "
        toggle = ("⏸ Выкл", f"adm:toggle:{ent}:{r['id']}") if on else ("▶️ Вкл", f"adm:toggle:{ent}:{r['id']}")
        kb.append([
            (f"✏️ {mark}{r['name']}", f"adm:edit:{ent}:{r['id']}"),
            (toggle[0], toggle[1]),
            ("🗑", f"adm:del:{ent}:{r['id']}"),
        ])
    kb.append([("➕ Добавить", f"adm:add:{ent}")])
    kb.append([("← Назад", "adm:menu")])
    return ikb(kb)


def category_kb():
    return ikb([
        [("🍟 Картофель фри", "adm:cat:fries")],
        [("🥤 Напитки", "adm:cat:drink")],
        [("Другое", "adm:cat:other")],
        [("❌ Отмена", "adm:cancel")],
    ])


# --- точки продаж ---

def location_list(rows):
    kb = []
    for r in rows:
        if r["active"]:
            kb.append([(f"✏️ {r['name']}", f"adm:loc:edit:{r['id']}"),
                       ("🗑", f"adm:loc:del:{r['id']}")])
        else:
            kb.append([(f"🚫 {r['name']} (скрыта) — включить", f"adm:loc:on:{r['id']}")])
    kb.append([("➕ Добавить точку", "adm:loc:add")])
    kb.append([("← К очереди", "adm:list")])
    return ikb(kb)


# --- администраторы ---

def admins_list(rows):
    kb = [[(f"{'👑' if r['is_superadmin'] else '👤'} "
            f"{r['name'] or r['username'] or r['user_id']}",
            f"adm:adminfo:{r['user_id']}"),
           ("🗑", f"adm:admdel:{r['user_id']}")] for r in rows]
    kb.append([("🔗 Пригласить по ссылке", "adm:inv")])
    kb.append([("👤 Добавить по ID/@username", "adm:admid")])
    kb.append([("← К очереди", "adm:list")])
    return ikb(kb)


def admin_card(user_id):
    """Карточка администратора: действия над одним человеком."""
    return ikb([
        [("🗑 Удалить администратора", f"adm:admdel:{user_id}")],
        [("← К админам", "adm:admins")],
    ])


def confirm_delete(yes_cb, no_cb):
    """Клавиатура подтверждения удаления: «Да, удалить» / «Отмена»."""
    return ikb([[
        ("✅ Да, удалить", yes_cb),
        ("❌ Отмена", no_cb),
    ]])


def cancel_kb():
    """Кнопка отмены для пошаговых форм ввода."""
    return ikb([[("❌ Отмена", "adm:cancel")]])


def invite_locations(locations):
    kb = [[(f"📍 {r['name']}", f"adm:invloc:{r['id']}")] for r in locations]
    kb.append([("🌐 Все точки", "adm:invloc:all")])
    kb.append([("← Назад", "adm:admins")])
    return ikb(kb)


def invite_user_locations(locations):
    """Выбор точки для ручного добавления админа (по ID/@username)."""
    kb = [[(f"📍 {r['name']}", f"adm:invu:{r['id']}")] for r in locations]
    kb.append([("🌐 Все точки", "adm:invu:all")])
    kb.append([("❌ Отмена", "adm:cancel")])
    return ikb(kb)


# --- заказ по телефону (префикс po:) ---

_CAT_LABELS = {"fries": "🍟 Картофель фри", "drink": "🥤 Напитки", "other": "🍴 Другое"}


def phone_locations(locations):
    kb = [[(f"📍 {r['name']}", f"adm:phone_loc:{r['id']}")] for r in locations]
    kb.append([("← К очереди", "adm:list")])
    return ikb(kb)


def offline_locations(locations):
    kb = [[(f"📍 {r['name']}", f"adm:offline_loc:{r['id']}")] for r in locations]
    kb.append([("← К очереди", "adm:list")])
    return ikb(kb)


def po_categories(category_codes):
    rows = [("🥙 Шаурма", "po:cat:shawarma")]
    for c in category_codes:
        if c in _CAT_LABELS:
            rows.append((_CAT_LABELS[c], f"po:cat:{c}"))
    rows.append(("✅ Оформить заказ", "po:done"))
    rows.append(("❌ Отмена", "po:cancel"))
    return ikb([[r] for r in rows])


def po_sizes(rows):
    kb = [[(f"{r['name']} — {money(r['price'])}", f"po:sz:{r['id']}")] for r in rows]
    kb.append([("← Назад", "po:home")])
    kb.append([("❌ Отмена", "po:cancel")])
    return ikb(kb)


def po_shawarmas(rows, size_price):
    kb = [[(f"{r['name']} — {money(size_price + r['price_surcharge'])}", f"po:sh:{r['id']}")]
          for r in rows]
    kb.append([("← Другой размер", "po:cat:shawarma")])
    kb.append([("❌ Отмена", "po:cancel")])
    return ikb(kb)


def po_addons(rows, chosen):
    kb = [[(f"{'✅ ' if r['id'] in chosen else '＋ '}{r['name']} — {money(r['price'])}",
            f"po:ad:{r['id']}")] for r in rows]
    kb.append([("Готово", "po:ad_ok")])
    kb.append([("← Назад", "po:cat:shawarma")])
    kb.append([("❌ Отмена", "po:cancel")])
    return ikb(kb)


def po_products(rows):
    kb = [[(f"{r['name']} — {money(r['price'])}", f"po:prod:{r['id']}")] for r in rows]
    kb.append([("← Назад", "po:home")])
    kb.append([("❌ Отмена", "po:cancel")])
    return ikb(kb)


def po_after_add():
    return ikb([
        [("🍽 Добавить ещё", "po:home")],
        [("✅ Оформить заказ", "po:done")],
        [("❌ Отмена", "po:cancel")],
    ])


def po_confirm():
    return ikb([
        [("✅ Подтвердить", "po:confirm")],
        [("❌ Отмена", "po:cancel")],
    ])
