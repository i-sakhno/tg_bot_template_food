"""Клавиатуры админской части."""
from . import ikb


def new_order(order_id, code):
    """Кнопки под уведомлением о новом заказе — действие в один тап."""
    return ikb([
        [(f"🔥 Взять #{code} в работу", f"adm:start:{order_id}")],
        [("📋 Очередь заказов", "adm:list")],
    ])


def menu_entities():
    return ikb([
        [("📏 Размеры", "adm:ent:sizes")],
        [("🥙 Виды шаурмы", "adm:ent:shawarmas")],
        [("➕ Добавки", "adm:ent:addons")],
        [("🍟 Напитки и фри", "adm:ent:products")],
        [("← К очереди", "adm:list")],
    ])


def entity_list(rows, ent):
    kb = [[(f"✏️ {r['name']}", f"adm:edit:{ent}:{r['id']}"),
           ("🗑", f"adm:del:{ent}:{r['id']}")] for r in rows]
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
