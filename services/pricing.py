"""Форматирование цен и расчёт стоимости позиций (снимки для корзины/заказа).

Время готовки больше не хранится и не считается — его задаёт мастер при взятии
заказа в работу, поэтому в снимке позиции поля prep нет.
"""
import config


def money(x):
    return f"{x:.2f} {config.CURRENCY}"


def fmt_time(seconds):
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return "меньше минуты"
    m = int(round(seconds / 60.0))
    if m < 60:
        return f"~{m} мин"
    return f"~{m // 60} ч {m % 60:02d} мин"


def item_price(it):
    return float(it["price"]) * int(it.get("qty", 1))


def item_name(it):
    name = it["title"]
    if int(it.get("qty", 1)) > 1:
        name += f" ×{it['qty']}"
    return name


def order_price(items):
    return sum(item_price(i) for i in items)


def build_shawarma_item(size, shawarma, addons):
    base = size["name"].split(" · ")[0]
    title = f"{base} · {shawarma['name']}"
    if addons:
        title += " + " + ", ".join(a["name"].lower() for a in addons)
    price = size["price"] + shawarma["price_surcharge"] + sum(a["price"] for a in addons)
    return {
        "title": title,
        "price": price,
        "qty": 1,
        "meta": {
            "kind": "shawarma",
            "size_id": size["id"],
            "shawarma_id": shawarma["id"],
            "addon_ids": [a["id"] for a in addons],
        },
    }


def build_product_item(product):
    return {
        "title": product["name"],
        "price": product["price"],
        "qty": 1,
        "meta": {
            "kind": "product",
            "product_id": product["id"],
            "category": product["category"],
        },
    }
