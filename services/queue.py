"""Оценка очереди и времени ожидания (симуляция цеха)."""
import config

STATUS = {
    "new": "🕐 в очереди",
    "cooking": "🔥 в работе",
    "ready": "✅ готово, забирайте",
    "done": "✔️ выдан",
    "canceled": "✖️ отменён",
}
ACTIVE = ("new", "cooking")


def remaining(o, now):
    """Сколько секунд работы ещё осталось у заказа."""
    if o["status"] == "cooking":
        elapsed = now - (o["started_at"] or now)
        return max(45.0, o["work"] - elapsed)
    return float(o["work"])


def schedule(rows, now, extra_work=None, stations=None):
    """
    Симуляция: `stations` параллельных мест точки (по умолчанию config.STATIONS),
    FIFO по времени создания. Возвращает (eta, position, finish_by_id).
    Если extra_work не задан, возвращает eta=None (только карту финишей).
    """
    places = stations if stations is not None else config.STATIONS
    free = [now] * max(1, int(places))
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
