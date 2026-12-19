"""Reply buttons send ordinary Telegram messages. Only route navigation here."""
from telegram import KeyboardButton, ReplyKeyboardMarkup

ROWS = (
    (('🎰','Игры','games','primary'), ('📅','Бонусы','bonus','success')),
    (('💰','Баланс','balance','primary'), ('⭐','Пополнить','shop','success')),
    (('🏠','Меню','start','primary'), ('👤','Профиль','profile','primary'), ('🍌','Вывод','withdraw','success')),
)
ADMIN = ('👑','Управление','admin','primary')
ACTIONS = {text:cmd for row in (*ROWS,(ADMIN,)) for icon,title,cmd,_ in row
           for text in (title,icon+' '+title)}


def keyboard(ids, admin=False, styled=True):
    rows = []
    for row in (*ROWS, (ADMIN,)) if admin else ROWS:
        buttons = []
        for icon,title,_,color in row:
            custom = ids.get(icon)
            buttons.append(KeyboardButton(title if custom else f'{icon} {title}',
                icon_custom_emoji_id=custom, style=color if styled else None))
        rows.append(buttons)
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True,
        input_field_placeholder='Выбери раздел или введи команду')
