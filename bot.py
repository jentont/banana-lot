from quick import ACTIONS, keyboard
import testnet_pay
from storage import database_path, backup, periodic_backup
import sys
import asyncio, os, html, getpass, re
from pathlib import Path
from telegram import (Bot, InputSticker, InputFile, InlineKeyboardButton as Button,
                      InputMediaPhoto, InlineKeyboardMarkup, LabeledPrice, BotCommand)
from telegram.error import TelegramError, BadRequest, InvalidToken
from store import Store, HOME, names, MENU, BONUS

ROOT=Path(__file__).resolve().parent
ICONS='🍌 🎰 🎲 🃏 💣 🎯 🪙 🎁 🍀 ⭐ 😢 🏠 💰 👤 🏆 📅'.split()
media={p.stem:p for p in (ROOT/'assets'/'gold').glob('*.png')}
media.update({p.stem:p for p in (ROOT/'assets'/'sections').glob('*.jpg') if p.stem!='admin'})
BANNERS={'top':'leaders','jackpot':'slots','buy':'shop','accept':'shop','reserve':'withdraw','daily':'bonus'}

# Reopen current server state from older Telegram messages. Only the daily
# reward can credit funds here, guarded by its transactional 24-hour check.
REUSABLE = {
    'spin','promo','sandbox',
    'start','games','jackpot','bonus','daily','balance','shop','profile','help','terms',
    'top','leaders','ref','emoji','last','resume','tickets','support','withdraw',
}

def reusable_button(action):
    if re.fullmatch(r'testcheck [0-9a-f]{24}',action):
        return True
    if action in REUSABLE or action in names:
        return True
    key, _, arg = action.partition(' ')
    if key == 'ticket':
        return bool(re.fullmatch(r'[0-9]{1,19}', arg))
    # Amount selection previews the rules. Starting the game still requires
    # a fresh play confirmation.
    return key in names and bool(re.fullmatch(r'[0-9]{1,5}', arg))

async def pack(bot,owner):
    name='banana_yellow_v1_by_'+bot.username
    try:
        result=await bot.get_sticker_set(name)
    except BadRequest as e:
        if 'stickerset_invalid' not in str(e).lower() and 'sticker set' not in str(e).lower():
            raise
        if not owner:
            return {},''
        stickers=[InputSticker(InputFile((ROOT/'emoji'/f'{i}.webm').read_bytes(),filename=f'{i}.webm',attach=True),emoji_list=[icon],format='video') for i,icon in enumerate(ICONS)]
        await bot.create_new_sticker_set(owner,name,'Banana Lot • Yellow',stickers,sticker_type='custom_emoji',write_timeout=60)
        result=await bot.get_sticker_set(name)
    return {s.emoji:s.custom_emoji_id for s in result.stickers if s.custom_emoji_id},'https://t.me/addemoji/'+name

def layout(text,buttons,nonce,ids,link):
    caption=html.escape(text)
    if ids:
        caption=re.sub('|'.join(map(re.escape,ids)),lambda m:f'<tg-emoji emoji-id="{ids[m[0]]}">{m[0]}</tg-emoji>',caption)
    rows=[]
    width=5 if len(buttons)>=25 else 3 if len(buttons)==17 else 2
    groups=[buttons[i:i+width] for i in range(0,len(buttons),width)]
    if buttons==MENU:
        groups=[buttons[:1],buttons[1:3],buttons[3:]]
    if buttons==BONUS:
        groups=[[button] for button in buttons]
    for group in groups:
        row=[]
        for label,action in group:
            icon=next((x for x in ids if label.startswith(x+' ')),None)
            if testnet_pay.valid_url(action):
                row.append(Button(label.split(' ',1)[1] if icon else label,url=action,icon_custom_emoji_id=ids.get(icon)))
                continue
            fallback={'withdraw':'💰','tickets':'📋','terms':'📋','help':'📋','support':'👤',
                      'ref':'👤','buy':'⭐','accept':'⭐','reserve':'💰','last':'🏆'}.get(action.split()[0],'🍌')
            if label=='▫️' or label=='🍌' or label.isdecimal():fallback=None
            row.append(Button(label[len(icon):].strip() if icon else label,
                              style='primary' if action=='games' else None,callback_data=nonce+':'+action,icon_custom_emoji_id=ids.get(icon or fallback)))
        rows.append(row)
    if link and ('BANANA LOT' in text or 'Yellow Pack' in text):
        rows.append([Button('Добавить эмодзи',url=link,icon_custom_emoji_id=ids.get('🍌'))])
    return caption,InlineKeyboardMarkup(rows) if rows else None

class Hub:
    def __init__(self,bot,store,ids,link):
        self.bot,self.store,self.ids,self.link=bot,store,ids,link
        self.files={}
    async def send(self,u,result,*,query=None,action=''):
        if not result:
            return
        text,buttons,asset,nonce=result
        if asset=='invoice':
            await self.bot.send_invoice(chat_id=u,title=f'{buttons} игровых бананов',description=self.store.terms,
                payload=text,currency='XTR',prices=[LabeledPrice('Бананы',buttons)],
                provider_token='',start_parameter='stars')
            return
        if 'Yellow Pack' in text and not self.link:
            text+='\nПак пока не опубликован.'
        cmd=action.partition(' ')[0]
        if cmd in ('spin','promo') or (cmd=='submit' and any(a=='promo' for _,a in buttons)):
            cmd='bonus'
        banner=asset if asset in media else BANNERS.get(cmd,cmd)
        if asset=='start' and (query or cmd=='menu'):
            banner='menu'
        if banner not in media:banner='start'
        panel=getattr(self,'panel',None)
        admin=bool(panel and panel.allowed(u))
        # Telegram only accepts inline keyboards on edited messages.
        # The persistent keyboard stays attached to the original /start.
        use_photo=len(text.encode('utf-16-le'))<=2048
        for plain in (False,True):
            icons={} if plain else self.ids
            caption,kb=layout(text,buttons,nonce,icons,self.link)
            if asset=='start' and not query:
                kb=keyboard(panel.icons if admin and not plain else icons,admin,styled=not plain)
            kw=dict(parse_mode='HTML',reply_markup=kb)
            try:
                if use_photo:
                    file=self.files.get(banner) or media[banner].read_bytes()
                    if query:
                        photo=InputMediaPhoto(file,caption=caption,parse_mode='HTML')
                        msg=await query.edit_message_media(media=photo,reply_markup=kb)
                    else:
                        msg=await self.bot.send_photo(chat_id=u,photo=file,caption=caption,**kw)
                    if getattr(msg,'photo',None):
                        self.files[banner]=msg.photo[-1].file_id
                elif query and not query.message.photo and not query.message.animation:
                    await query.edit_message_text(text=caption,**kw)
                else:
                    await self.bot.send_message(chat_id=u,text=caption,**kw)
                return
            except BadRequest as exc:
                if 'message is not modified' in str(exc).lower():return
                self.files.pop(banner,None)
                if plain:
                    # Deleted or otherwise uneditable message. Never replay the action.
                    if query and use_photo:
                        await self.bot.send_photo(chat_id=u,photo=media[banner].read_bytes(),caption=caption,**kw)
                    else:
                        await self.bot.send_message(chat_id=u,text=caption,**kw)
    async def update(self,update):
        q=update.pre_checkout_query
        if q:
            ok=self.store.check(q.from_user.id,q.invoice_payload,q.total_amount,q.currency)
            await q.answer(ok=ok,error_message=None if ok else 'Открой новый счёт через /shop.')
            return
        m=update.effective_message
        if not m or not update.effective_user or m.chat.type!='private':
            return
        u=update.effective_user.id
        query=update.callback_query
        if query and (query.data or '').startswith('wd:'):
            from withdrawal_alerts import decide
            if m.chat.id==u:
                await decide(query,u,self.store)
            return
        quick=ACTIONS.get((m.text or '').strip()) if not query and not m.successful_payment else None
        if (quick or (query and not (query.data or '').startswith('adm:'))) and hasattr(self,'panel'):
            self.panel.sessions.pop(u,None)
        if hasattr(self,'panel') and not m.successful_payment and (not quick or quick=='admin') and await self.panel.receive(update):
            return
        nonce=None
        if query:
            nonce,_,action=(query.data or '').partition(':')
            if not action.strip() or not nonce:
                return
            if reusable_button(action):
                nonce=None
        elif m.successful_payment:
            p=m.successful_payment
            msg=self.store.credit(u,p.invoice_payload,p.total_amount,p.currency,p.telegram_payment_charge_id)
            await self.bot.send_message(u,msg+'\n/start')
            return
        else:
            words=(quick or m.text or '').split()
            cmd=words[0].lstrip('/').split('@')[0].lower() if words else 'start'
            if cmd=='id':
                return await self.bot.send_message(u,str(u))
            if cmd in ('move','play','free','buy','accept','reserve','submit','testbuy','testcheck') or not cmd:
                cmd='start'
            action=' '.join([cmd,*words[1:]])
            if not quick and m.text and not m.text.startswith('/') and self.store.load(u).get('form'):
                action='submit '+m.text.strip()
        try:
            result=await self.store.handle_online(u,action,update.update_id,self.bot.username,nonce)
        except ValueError as e:
            if query:
                await query.answer(str(e)[:190],show_alert=True)
                return
            await self.bot.send_message(u,str(e)+'\n/start · /balance · /resume')
            return
        if query:
            try:await query.answer()
            except TelegramError:pass
        # A stale confirmation must never repeat an operation or post a
        # warning to the chat. The current keyboard remains valid.
        if query and result and not result[3]:
            return
        await self.send(u,result,query=query,action='menu' if quick=='start' else action)

def parse_owner_ids(value):
    """Keep the original order for Telegram sticker-set ownership."""
    ids = []
    for position, field in enumerate(value.split(','), 1):
        field = field.strip()
        if not field:
            continue
        if not (field.isascii() and field.isdecimal() and len(field) <= 16 and 0 < int(field) < 2**52):
            raise ValueError(f'OWNER_ID: invalid Telegram ID at position {position}. Use numbers separated by commas.')
        ids.append(int(field))
    if value.strip() and not ids:
        raise ValueError('OWNER_ID: expected at least one numeric Telegram ID.')
    return tuple(dict.fromkeys(ids))


async def main():
    interactive=sys.stdin.isatty() and not os.getenv('DATA_DIR')
    token=os.getenv('BOT_TOKEN','').strip()
    if not token and interactive:
        token=getpass.getpass('BotFather token (hidden): ').strip()
    if not token:
        raise SystemExit('Set BOT_TOKEN in the hosting environment.')
    owner_text=os.getenv('OWNER_ID','').strip()
    if not owner_text and interactive:
        owner_text=input('Owner Telegram IDs, comma-separated (Enter disables admin access and emoji creation): ').strip()
    try:
        owners=parse_owner_ids(owner_text)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    owner=owners[0] if owners else 0
    if not owner:
        print('OWNER_ID missing: administration disabled.')
    async with Bot(token) as bot:
        path=database_path()
        db=Store(path,owners)
        db.testnet_file=path.parent/'crypto-testnet.key'
        sandbox_worker=asyncio.create_task(testnet_pay.poll(db))
        (path.parent/'.banana-initialized').touch()
        backup(path)
        backup_worker=asyncio.create_task(periodic_backup(path))
        print('Connected @'+bot.username)
        from withdrawal_alerts import deliver as deliver_alerts
        alert_worker=asyncio.create_task(deliver_alerts(bot,db))
        from mini import launch
        mini_runner=await launch(bot,db,owners)
        from branding import apply_profile,admin_pack
        await apply_profile(bot,db)
        try:
            ids,link=await pack(bot,owner)
            print(link or 'No pack. Send /id, restart with owner ID.')
        except TelegramError as e:
            print('Emoji setup:',type(e).__name__,str(e).replace(token,'***'))
            ids,link={},''
        hub=Hub(bot,db,ids,link)
        from telegram_admin import Panel
        hub.panel=Panel(bot,db,owners,crypto_file=path.parent/'crypto-pay.key')
        hub.panel.icons=ids.copy()
        try:
            hub.panel.icons.update(await admin_pack(bot,owner))
            hub.ids.update(hub.panel.icons)
        except TelegramError as e:
            print('Admin emoji:',type(e).__name__)
        db.emoji_ids=hub.ids
        commands=dict(jackpot='Джекпот 777',start='Главное меню',balance='Баланс',shop='Пополнить за Stars',games='Игры',daily='Бонус',leaders='Лидеры',tickets='Тикеты',withdraw='Вывод от 500 🍌',resume='Продолжить',last='Результат',emoji='Эмодзи',ref='Друзья',top='Турнир',help='Правила',terms='Условия',paysupport='Поддержка',id='Мой ID',bonus='Бонусы',profile='Профиль',stop='Отключить рассылки',subscribe='Включить рассылки',**names)
        commands.update(spin='Бесплатный спин',promo='Активировать промокод')
        await bot.set_my_commands([BotCommand(k,v) for k,v in commands.items()])
        from mailer import deliver
        worker=asyncio.create_task(deliver(bot,db))
        offset=None
        while True:
            try:
                updates=await bot.get_updates(offset=offset,timeout=25,allowed_updates=['message','callback_query','pre_checkout_query'])
            except TelegramError as e:
                print('Polling:',type(e).__name__)
                await asyncio.sleep(4)
                continue
            for update in sorted(updates,key=lambda x:x.pre_checkout_query is None):
                try:
                    await hub.update(update)
                except TelegramError as e:
                    print('Delivery:',update.update_id,type(e).__name__)
            if updates:
                offset=max(x.update_id for x in updates)+1

if __name__=='__main__':
    try:
        asyncio.run(main())
    except InvalidToken:
        print('Invalid BotFather token.')
    except KeyboardInterrupt:
        pass

