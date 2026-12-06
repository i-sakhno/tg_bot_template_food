"""Общие хелперы клавиатур."""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def ikb(rows):
    """Строит inline-клавиатуру из списка строк вида [(текст, callback_data), ...]."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t, callback_data=d) for t, d in row]
            for row in rows
        ]
    )
