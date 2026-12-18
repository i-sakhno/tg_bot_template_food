"""Очередь и ожидание: время готовности задаёт мастер при взятии заказа в работу.

Никакой симуляции по времени готовки нет: показываем и отсчитываем только то,
что указал мастер (orders.eta_minutes / orders.eta_at).
"""
STATUS = {
    "new": "🕐 в очереди",
    "cooking": "🔥 в работе",
    "ready": "✅ готово, забирайте",
    "done": "✔️ выдан",
    "canceled": "✖️ отменён",
}
ACTIVE = ("new", "cooking")


def _field(o, name):
    try:
        return o[name]
    except (KeyError, IndexError):
        return None


def eta_minutes(o):
    return _field(o, "eta_minutes")


def eta_at(o):
    return _field(o, "eta_at")


def remaining(o, now):
    """Сколько секунд осталось до готовности по оценке мастера (или None)."""
    if o["status"] != "cooking":
        return None
    t = eta_at(o)
    if not t:
        return None
    return max(0.0, float(t) - now)


def max_remaining(rows, now):
    """Максимальный остаток среди заказов в работе (или None)."""
    lefts = [r for r in (remaining(o, now) for o in rows) if r is not None]
    return max(lefts) if lefts else None
