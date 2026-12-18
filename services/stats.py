"""Статистика и отчёт по итогам рабочего дня."""
import csv
import io
import json
import time

from services import pricing

SOURCE_LABELS = {
    "telegram": "📱 Telegram",
    "manual": "➕ Оформить заказ",
}
_STATUS_LABELS = {
    "new": "новый",
    "cooking": "готовится",
    "ready": "готов",
    "done": "выдан",
    "canceled": "отменён",
}


def order_source(o):
    """Источник заказа: telegram или manual (оформлен персоналом).

    Старые значения phone/offline читаются как manual. Безопасно для старых строк.
    """
    try:
        src = o["source"]
    except (KeyError, IndexError):
        src = None
    if src:
        return "telegram" if src == "telegram" else "manual"
    try:
        legacy_phone_order = o["phone_order"]
    except (KeyError, IndexError):
        legacy_phone_order = 0
    return "manual" if legacy_phone_order else "telegram"


def build_day_stats(rows):
    """Агрегированная статистика по списку заказов за день."""
    active = [o for o in rows if o["status"] != "canceled"]
    by_source = {k: {"count": 0, "revenue": 0.0} for k in ("telegram", "manual")}
    client_keys = set()
    for o in active:
        src = order_source(o)
        bucket = by_source.setdefault(src, {"count": 0, "revenue": 0.0})
        bucket["count"] += 1
        bucket["revenue"] += float(o["total"] or 0)
        if o["user_id"]:
            client_keys.add(("user", o["user_id"]))
        elif o["client_phone"]:
            client_keys.add(("phone", o["client_phone"]))
        else:
            client_keys.add(("order", o["id"]))
    count = len(active)
    revenue = sum(float(o["total"] or 0) for o in active)
    return {
        "count": count,
        "revenue": revenue,
        "avg": revenue / count if count else 0.0,
        "clients": len(client_keys),
        "by_source": by_source,
        "canceled": len(rows) - count,
    }


def summary_text(stats, now):
    """Короткое сообщение с ключевыми цифрами дня (HTML)."""
    date = time.strftime("%d.%m.%Y", time.localtime(now))
    lines = [
        f"📊 <b>Итоги дня — {date}</b>",
        "",
        f"Заказов: <b>{stats['count']}</b>",
        f"Выручка: <b>{pricing.money(stats['revenue'])}</b>",
        f"Средний чек: <b>{pricing.money(stats['avg'])}</b>",
        f"Клиентов: <b>{stats['clients']}</b>",
    ]
    if stats["canceled"]:
        lines.append(f"Отменённых: {stats['canceled']}")
    lines.append("")
    lines.append("<b>По источникам:</b>")
    for key in ("telegram", "manual"):
        s = stats["by_source"].get(key, {"count": 0, "revenue": 0.0})
        lines.append(f"{SOURCE_LABELS[key]}: {s['count']} · {pricing.money(s['revenue'])}")
    return "\n".join(lines)


def build_csv(rows, loc_by_id):
    """CSV с построчным списком заказов (открывается в Excel)."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Номер", "Точка", "Источник", "Статус", "Имя",
                     "Состав", "Сумма", "Создан"])
    for o in rows:
        items = json.loads(o["items"])
        src = order_source(o)
        loc = loc_by_id.get(o["location_id"])
        writer.writerow([
            o["code"],
            loc["name"] if loc else "",
            SOURCE_LABELS.get(src, src),
            _STATUS_LABELS.get(o["status"], o["status"]),
            o["client_name"] or "",
            "; ".join(pricing.item_name(it) for it in items),
            f"{float(o['total'] or 0):.2f}".replace(".", ","),
            time.strftime("%H:%M", time.localtime(o["created_at"])),
        ])
    return buf.getvalue().encode("utf-8-sig")
