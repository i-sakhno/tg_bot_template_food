"""FSM-состояния бота."""
from aiogram.fsm.state import State, StatesGroup


class BuildShawarma(StatesGroup):
    """Поток сборки шаурмы: размер → вид → добавки → в корзину."""
    choosing = State()


class OrderCheckout(StatesGroup):
    """Оформление: имя → телефон → подтверждение."""
    waiting_name = State()
    waiting_phone = State()
    waiting_confirm = State()


class AdminMenu(StatesGroup):
    """Пошаговый ввод/редактирование позиции меню."""
    waiting_value = State()


class AdminLocation(StatesGroup):
    """Пошаговый ввод/редактирование точки продаж."""
    waiting_value = State()


class AdminInvite(StatesGroup):
    """Добавление администратора по ID/@username."""
    waiting_value = State()


class PhoneOrder(StatesGroup):
    """Оформление заказа персоналом: сборка → имя (опц.) → телефон (опц.) → подтверждение."""
    building = State()
    waiting_name = State()
    waiting_phone = State()
    waiting_confirm = State()
