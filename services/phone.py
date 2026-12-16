"""Нормализация и валидация телефонных номеров."""
import re

COUNTRY_CODE = "375"


def normalize_phone(phone):
    """Приводит телефон к единому формату.

    Белорусские номера в любом привычном виде → ``+375XXXXXXXXX``.
    Иные полные международные номера (11–15 цифр, например +7/+48) → ``+<цифры>``.
    Если номер не похож на телефон — возвращает ``None``.
    """
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if not digits:
        return None

    # Беларусь: уже полный международный 375 + 9 цифр.
    if digits.startswith(COUNTRY_CODE):
        return "+" + digits if len(digits) == 12 else None
    # Национальный с «8»: 8 0XX XXX-XX-XX (11 цифр) → 375 XX XXX-XX-XX.
    if digits.startswith("80"):
        return "+" + COUNTRY_CODE + digits[2:] if len(digits) == 11 else None
    # Национальный без «8»: 0XX XXX-XX-XX (10 цифр) → 375 XX XXX-XX-XX.
    if digits.startswith("0"):
        return "+" + COUNTRY_CODE + digits[1:] if len(digits) == 10 else None
    # Только местный номер без кода страны (9 цифр) → 375 + номер.
    if len(digits) == 9:
        return "+" + COUNTRY_CODE + digits

    # Прочие полные международные номера — оставляем как есть.
    if 11 <= len(digits) <= 15:
        return "+" + digits
    return None
