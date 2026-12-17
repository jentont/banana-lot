"""Profile defaults and the separate nine-icon admin pack."""
from pathlib import Path
from hashlib import sha256
from telegram import InputProfilePhotoStatic, InputFile, InputSticker
from telegram.error import BadRequest, TelegramError

ROOT=Path(__file__).resolve().parent
NAME='Banana Lot 🍌'
SHORT='8 мини-игр с бананами, ежедневные бонусы и турниры. Игровые очки без вывода. 18+'
DESCRIPTION="""🍌 Добро пожаловать в Banana Lot!

Выбери одну из 8 мини-игр — от костей и блэкджека до «Мин» и «Лаки банана».

🎁 100 бананов и бесплатный спин каждые 24 часа
🏆 Турниры по выходным
⭐ Покупки через Telegram Stars по желанию

Бананы — игровые очки без обмена и вывода. 18+
Нажми «Старт», чтобы открыть меню."""
ADMIN_ICONS='👑 📊 👥 🎮 💳 📣 🛠 📋 🔑'.split()

async def apply_profile(bot,store):
    db=store.db
    async def once(field,value,send):
        key=f'profile_{bot.id}_{field}'
        fingerprint=sha256(value).hexdigest()
        if db.execute('SELECT v FROM settings WHERE k=?',(key,)).fetchone()==(fingerprint,):
            return
        try:
            if await send():
                with db:
                    db.execute('REPLACE INTO settings VALUES(?,?)',(key,fingerprint))
        except TelegramError as exc:
            print('Profile:',field,type(exc).__name__)
    for lang in ('','ru'):
        for field,value,fn in [('name',NAME,bot.set_my_name),('about',SHORT,bot.set_my_short_description),('description',DESCRIPTION,bot.set_my_description)]:
            await once(field+lang,value.encode(),lambda:fn(value,language_code=lang))
    avatar=(ROOT/'assets/avatar.jpg').read_bytes()
    await once('avatar',avatar,lambda:bot.set_my_profile_photo(InputProfilePhotoStatic(InputFile(avatar,filename='avatar.jpg',attach=True))))
    
async def admin_pack(bot,owner):
    if not owner:return {}
    name='banana_admin_v1_by_'+bot.username
    try:
        result=await bot.get_sticker_set(name)
    except BadRequest as e:
        if 'stickerset_invalid' not in str(e).lower() and 'sticker set' not in str(e).lower():raise
        items=[InputSticker(InputFile((ROOT/'emoji'/f'{i}.webm').read_bytes(),filename=f'{i}.webm',attach=True),emoji_list=[symbol],format='video') for i,symbol in enumerate(ADMIN_ICONS,16)]
        await bot.create_new_sticker_set(owner,name,'Banana Lot • Admin',items,sticker_type='custom_emoji',write_timeout=60)
        result=await bot.get_sticker_set(name)
    return {s.emoji.replace('\ufe0f',''):s.custom_emoji_id for s in result.stickers if s.custom_emoji_id}
