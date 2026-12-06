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
