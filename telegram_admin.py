import tickets
import promos
"""Native private-chat admin menu. All permissions checked on each update."""
from pathlib import Path
import html,re
import csv, io, secrets, sqlite3, time
from datetime import datetime, timezone, timedelta
from games import PAYOUT,names, LABELS, ODDS, description
from admin_ops import change,segment,now

ASSETS=Path(__file__).resolve().parent/'assets'
SECTIONS={'home':'home','stats':'stats','users':'users','find':'users','user':'users','balance':'users','block':'users','games':'games','game':'games','toggle':'games','odds':'games','pay':'pay','mail':'mail','compose':'mail','history':'mail','pause':'mail','tools':'tools','check':'tools','picture':'tools','backup':'tools','csv':'tools','log':'log','admins':'admins','add':'admins','remove':'admins'}
BACK=[('👑 Админка','home')]
# Only navigation may be reopened outside the session that drew the button.
# Never accept arbitrary commands or confirmations from callback data.
NAVIGATION = {
    'home','stats 1','stats 7','stats 30','users','games','pay','mail','tools',
    'log','queue','cash','contact','promos','admins','history','crypto','find','newpromo',
    *('game '+key for key in names),
}
SECTIONS.update(contact='tools',cash='home',queue='home',case='home',crypto='pay',promos='tools')

def navigation(data):
    action=data.removeprefix('adm:nav:')
    if data.startswith('adm:nav:') and (action in NAVIGATION or
            re.fullmatch(r'(?:case|user|users|queue|cash|promos) [0-9]{1,18}',action)):
        return action
    return None
CANCEL=[('Отмена','home')]
GROUPS={'all':'Все подписанные','week':'Активные за 7 дней','paid':'С пополнениями'}
def expected(k,odds):
    if k not in PAYOUT:return ''
    mean=sum(p*v for p,v in zip(odds[k],PAYOUT[k]))/100
    return f'\nСредняя выплата до округления — {mean:g}%.'+(' ⚠️ Ставки не покрывают выплаты.' if mean>=100 else '')

def stamp(t):
    return datetime.fromtimestamp(t,timezone(timedelta(hours=3))).strftime('%d.%m %H:%M') if t else '—'

class Panel:
    def __init__(self,bot,store,owner,demo=False,*,crypto_file=None):
        self.crypto_file=None if demo else crypto_file
        self.bot,self.store,self.demo=bot,store,demo
        ids=(owner,) if isinstance(owner,int) else owner
        self.owners=frozenset(uid for uid in ids if uid>0)
        self.db=store.db
        self.sessions={}
        self.icons={}
        self.files={}
        if self.owners:
            with self.db:
                saved=self.db.execute("SELECT v FROM settings WHERE k='role_owner'").fetchone()
                previous=set(map(int,saved[0].split(','))) if saved else set()
                if previous.isdisjoint(self.owners) or self.second() in self.owners:
                    self.db.execute("DELETE FROM settings WHERE k='second_admin'")
                current=','.join(map(str,sorted(self.owners)))
                self.db.execute("REPLACE INTO settings VALUES('role_owner',?)",(current,))
    def second(self):
        row=self.db.execute("SELECT v FROM settings WHERE k='second_admin'").fetchone()
        return int(row[0]) if row else 0
    def allowed(self,u):
        return bool(self.owners and u>0 and (u in self.owners or u==self.second()))
    async def receive(self,update):
        from telegram import InlineKeyboardMarkup,InlineKeyboardButton
        from telegram.error import TelegramError
        m=update.effective_message
        u=update.effective_user.id
        if m.chat.type!='private' or m.chat.id!=u:return False
        q=update.callback_query
        text=(m.text or '').strip()
        if q:
            if not (q.data or '').startswith('adm:'):return False
            try:await q.answer()
            except TelegramError:pass
            text=q.data
        elif text.split('@')[0]=='/admin' or text in ('👑 Управление','Управление'):
            text='/admin'
        elif (u in self.owners and self.crypto_file
              and self.sessions.get(u,{}).get('input') not in ('crypto','testnet')
              and re.fullmatch(r'[0-9]{1,16}:[A-Za-z0-9_-]{20,128}',text)):
            # Never pass a late credential to broadcasts or support after a restart.
            try:await m.delete()
            except TelegramError:pass
            await self.bot.send_message(u,'Токен не сохранён. Проверь удаление сообщения и открой /admin → Платежи → Crypto Pay.')
            return True
        elif not text or text.startswith('/') or not self.sessions.get(u,{}).get('input'):
            self.sessions.pop(u,None)
            return False
        elif text.startswith('adm:'):
            return True
        if q:
            session=self.sessions.get(u,{})
            if not navigation(text) and (session.get('until',0)<now() or text not in session.get('buttons',{})):
                # Legacy keyboards have opaque IDs. Restore the menu without
                # replaying an operation from an old confirmation.
                if not self.allowed(u) or not re.fullmatch(r'adm:[a-f0-9]{14}:[0-9]+',text):
                    return True
                text='/admin'
        if (q or text=='/admin') and self.allowed(u):
            user=self.store.load(u)
            if user.get('form') or user.get('reserve'):
                user.pop('form',None)
                user.pop('reserve',None)
                user['nonce']=secrets.token_hex(5)
                with self.db:self.store.save(u,user)
        notice=''
        if not q and self.sessions.get(u,{}).get('input') in ('crypto','testnet') and text!='/admin':
            from crypto_settings import save_token
            session=self.sessions.pop(u)
            try:
                await m.delete()
            except TelegramError:
                notice='Не удалось удалить сообщение. Удали его вручную и перевыпусти токен.'
            else:
                if u in self.owners and self.crypto_file and session['until']>=now():
                    sandbox=session['input']=='testnet'
                    path=self.store.testnet_file if sandbox else self.crypto_file
                    notice=await save_token(path,text,self.bot.token,sandbox=sandbox)
                else:
                    notice='Сессия истекла. Токен не сохранён.'
            text='/admin'
        result,buttons,doc=self.process(u,text)
        if notice:
            result=notice+'\n\n'+result
        if doc:
            filename,raw=doc
            await self.bot.send_document(u,raw,filename=filename,protect_content=filename!="description.png",write_timeout=60)
        from telegram import InputMediaPhoto
        from telegram.error import BadRequest
        section=self.sessions.get(u,{}).get('section') if buttons else None
        photo=section and len(result.encode('utf-16-le'))<=2048
        async def draw(ids,use_photo):
            rows=[]
            for i in range(0,len(buttons),2):
                row=[]
                for label,action in buttons[i:i+2]:
                    prefix,_,rest=label.partition(' ')
                    icon=ids.get(prefix)
                    default={'stats':'📊','tools':'🛠','users':'👥','games':'🎮','pay':'💳','mail':'📣','admins':'🔑'}.get(section,'📋')
                    row.append(InlineKeyboardButton(rest if icon and rest else label,callback_data=action,icon_custom_emoji_id=icon or ids.get(default)))
                rows.append(row)
            kw=dict(reply_markup=InlineKeyboardMarkup(rows) if rows else None)
            rich=html.escape(result)
            if ids:
                rich=re.sub('|'.join(map(re.escape,ids)),lambda m:f'<tg-emoji emoji-id="{ids[m[0]]}">{m[0]}</tg-emoji>',rich)
            if use_photo:
                path=ASSETS/('sections/admin.jpg' if section=='home' else f'admin_{section}.png')
                file=self.files.get(section) or path.read_bytes()
                if q:
                    msg=await q.edit_message_media(media=InputMediaPhoto(file,caption=rich,parse_mode='HTML'),**kw)
                else:
                    msg=await self.bot.send_photo(u,file,caption=rich,parse_mode='HTML',**kw)
                if getattr(msg,'photo',None):
                    self.files[section]=msg.photo[-1].file_id
            elif q and not m.photo and buttons:
                await q.edit_message_text(rich,parse_mode='HTML',**kw)
            else:
                await self.bot.send_message(u,rich,parse_mode='HTML',**kw)
        try:
            await draw(self.icons,photo)
        except BadRequest as exc:
            if 'message is not modified' in str(exc).lower():return True
            try:await draw({},photo)
            except BadRequest:
                self.files.pop(section,None)
                await draw({},False)
        return True
    def process(self,u,text):
        if not self.allowed(u):
            self.sessions.pop(u,None)
            return 'Нет доступа к управлению.',[],None
        session=self.sessions.get(u,{})
        if text=='/admin':
            action='home'
        elif navigation(text):
            action=navigation(text)
            session={}
        elif session.get('until',0)<now():
            return 'Сессия истекла. Открой /admin.',[],None
        elif text.startswith('adm:'):
            action=session.get('buttons',{}).get(text)
            if not action:return 'Кнопка устарела. Открой /admin.',[],None
        elif session.get('input'):
            action='input'
        else:
            return 'Открой /admin.',[],None
        section=SECTIONS.get(action.split()[0],session.get('section','home'))
        new={'until':now()+900,'section':section}
        self.sessions[u]=new
        try:
            title,items=self.page(u,action,text,session,new)
        except (ValueError,TypeError,OverflowError,sqlite3.Error) as e:
            title,items='Не выполнено. '+str(e)[:250],BACK
        key='adm:'+secrets.token_hex(7)+':'
        buttons=[(label,'adm:nav:'+target if navigation('adm:nav:'+target) else key+str(i))
                 for i,(label,target) in enumerate(items)]
        new['buttons']={cb:action for (_,cb),(_,action) in zip(buttons,items)}
        return title[:4000],buttons,new.get('doc')
    def page(self,u,action,text,prev,new):
        db=self.db
        sql=db.execute
        cfg=self.store.config()
        owner=u in self.owners
        cmd,_,arg=action.partition(' ')
        def ask(prompt,kind):
            new['input']=kind
            return prompt,CANCEL
        def confirm(prompt,payload):
            new['confirm']=payload
            return prompt,[('Подтвердить','yes')]+CANCEL
        def player(uid):
            if not sql('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone():
                raise ValueError('Игрок не найден. Он должен сначала отправить /start.')
            return self.store.load(uid)
        if cmd in ('promos','publish','newpromo','disablepromo','details') or (cmd=='input' and prev.get('input')=='promo'):
            if not owner:raise ValueError('Только владелец.')
            new['section']='tools'
            return promos.admin(db,u,action,text,prev,new,stamp)
        if cmd=='contact':
            if not owner:raise ValueError('Только владелец.')
            return ask(f'👤 Поддержка · {self.store.support}\nПришли новый @username. Изменение затронет и контакты по платежам и выводу.','contact')
        if cmd=='home':
            items=[('📊 Статистика','stats 7'),('👥 Игроки','users'),('🎮 Игры и шансы','games'),('💳 Платежи','pay'),('📣 Рассылки','mail'),('🛠 Инструменты','tools'),('📋 Журнал','log')]
            count=sql("SELECT count(*) FROM tickets WHERE status='open' AND amount=0").fetchone()[0]
            items.append((f'Тикеты · {count}','queue'))
            if owner:
                withdrawals=sql("SELECT count(*) FROM tickets WHERE amount>0 AND status IN ('open','approved')").fetchone()[0]
                items.append((f'Выводы · {withdrawals}','cash'))
            if owner:items.extend([('🎁 Промокоды','promos'),('👤 Поддержка','contact'),('🔑 Администраторы','admins')])
            return '👑 BANANA LOT\n\n'+('Владелец' if owner else 'Администратор')+f' · {u}\nИгр доступно {len(names)-len(cfg["disabled"])} из {len(names)}\n\n/start — вернуться к игре',items
        if cmd in ('cash','queue'):
            if cmd=='cash' and not owner:raise ValueError('Только владелец.')
            offset=int(arg or 0)
            rows=sql("SELECT id,amount,status FROM tickets WHERE status IN ('open','approved') AND (amount>0)=? ORDER BY id LIMIT 11 OFFSET ?",(cmd=='cash',offset)).fetchall()
            items=[(f'№{i} · '+('✓ ' if state=='approved' else '')+(f'{v} 🍌' if v else 'Поддержка'),f'case {i}') for i,v,state in rows[:10]]
            if offset:items.append(('Назад',f'{cmd} {offset-10}'))
            if len(rows)>10:items.append(('Дальше',f'{cmd} {offset+10}'))
            return ('Выводы · ✓ ожидает выдачи' if cmd=='cash' else 'Поддержка') if items else 'Очередь пуста',items+BACK
        if cmd=='case':
            row=sql("SELECT uid,body,amount,status,created FROM tickets WHERE id=? AND status IN ('open','approved')",(arg,)).fetchone()
            if not row or (row[2] and not owner):raise ValueError('Недоступно.')
            uid,body,amount,state,created=row
            info=f'№{arg} · {stamp(created)} МСК\nID {uid}\n{body}\n{tickets.STATUS[state]}'
            if not amount:return info,[('Ответить','reply '+arg),('Очередь','queue')]+BACK
            if state=='open':
                items=[('Одобрить','approved '+arg),('Отклонить','rejected '+arg)]
            else:
                actor=sql('SELECT actor FROM approvals WHERE ticket=?',(arg,)).fetchone()[0]
                info+=f'\nОтветственный · {actor}'
                items=[('Выдано вручную','paid '+arg),('Отменить и вернуть','refund '+arg)] if actor==u else []
            return info,items+[('Выводы','cash')]+BACK
        if cmd=='reply':return ask('Ответ игроку до 600 символов','reply '+arg)
        if cmd in ('approved','paid','rejected','refund') and owner:
            uid,amount=sql('SELECT uid,amount FROM tickets WHERE id=?',(arg,)).fetchone()
            question={'approved':'Одобрить? После ручной выдачи отметь заявку выданной.','paid':'Ты уже выдал вручную?','rejected':'Отклонить и вернуть резерв?','refund':'Выдачи не было? Вернуть резерв?'}[cmd]
            return confirm(f'№{arg} · ID {uid} · {amount} 🍌\n'+question,dict(cmd='ticket',id=arg,status='rejected' if cmd=='refund' else cmd,answer='',expected='approved' if cmd in ('paid','refund') else 'open'))
        if cmd=='stats':
            days=int(arg)
            start=((now()+10800)//86400+1-days)*86400-10800
            n,cost,prize,win,active=sql('select count(*),coalesce(sum(cost),0),coalesce(sum(prize),0),coalesce(sum(prize>cost),0),count(distinct uid) from rounds where ts>=?',(start,)).fetchone()
            stars=sql('select coalesce(sum(amount),0) from payments join receipts on id=charge where ts>=?',(start,)).fetchone()[0]
            total=sql('select count(*) from users').fetchone()[0]
            rows=sql('select game,count(*) from rounds where ts>=? group by game order by 2 desc',(start,))
            return f'📊 За {days} дн. · МСК\n\nИгроков всего {total} · играли {active}\nПартий {n} · с прибылью {win}\nСтавки {cost} 🍌\nВыплаты {prize} 🍌\nПокупки {stars} ⭐\n\n'+'\n'.join(f'{names.get(k,"Архив")} · {v}' for k,v in rows),[('Сегодня','stats 1'),('Неделя','stats 7'),('30 дней','stats 30')]+BACK
        if cmd=='pay':
            links=[('Crypto Pay','crypto')] if owner and self.crypto_file else []
            if owner and self.crypto_file and self.store.testnet_file:
                links.insert(0,('💳 Testnet','testnet'))
            n,total=sql('select count(*),coalesce(sum(amount),0) from payments').fetchone()
            rows=sql('select uid,amount,ts from payments left join receipts on id=charge order by payments.rowid desc limit 15')
            return f'⭐ Зачислено {total} Stars · {n} платежей\n\nПоследние операции · МСК\n'+'\n'.join(f'{stamp(t)} · {uid} · {a} ⭐' for uid,a,t in rows),links+BACK
        if cmd=='testnet':
            path=self.store.testnet_file
            if not owner or not self.crypto_file or not path:raise ValueError('Нет доступа.')
            if arg=='edit':
                return ask('💳 Пришли ключ от @CryptoTestnetBot → Crypto Pay. Сообщение будет удалено до проверки. Не присылай рабочий токен.','testnet')
            if arg=='remove':
                return 'Удалить тестовый ключ с сервера?',[('Удалить','testnet delete'),('Отмена','testnet')]
            if arg=='delete':
                try:path.unlink(missing_ok=True)
                except OSError:return 'Не удалось удалить ключ.',BACK
            saved=path.is_file()
            items=[('🔑 Заменить ключ' if saved else '🔑 Вставить ключ','testnet edit')]
            if saved:items.append(('Удалить ключ','testnet remove'))
            return '💳 Crypto Pay Testnet · '+('ключ сохранён' if saved else 'нет ключа')+'\nПополнить → Crypto Pay · Testnet. Только владельцам. 1 тестовый USDT = 80 тестовых 🍌. Без вывода.',items+[('Платежи','pay')]
        if cmd=='crypto':
            if not owner or not self.crypto_file:raise ValueError('Нет доступа.')
            if arg=='edit':
                return ask('Пришли только API-токен приложения Crypto Pay одним сообщением. Бот удалит сообщение перед проверкой. Не отправляй токен BotFather.','crypto')
            if arg=='remove':
                return 'Удалить токен с сервера? В Crypto Pay он останется действующим.',[('Удалить с сервера','crypto delete'),('Отмена','crypto')]
            if arg=='delete':
                try:self.crypto_file.unlink(missing_ok=True)
                except OSError:return 'Не удалось удалить токен.',BACK
            saved=self.crypto_file.is_file()
            items=[('Заменить токен' if saved else 'Вставить токен','crypto edit')]
            if saved:items.append(('Удалить токен','crypto remove'))
            status='Токен сохранён' if saved else 'Токен не задан'
            return f'Crypto Pay · {status}\nПополнение бананов доступно только через Stars.',items+[('Платежи','pay')]
        if cmd=='users':
            off=int(arg or 0)
            rows=sql('select id from users order by id desc limit 9 offset ?',(off,)).fetchall()
            items=[(str(x[0]),f'user {x[0]}') for x in rows[:8]]
            if off:items.append(('Назад',f'users {off-8}'))
            if len(rows)>8:items.append(('Дальше',f'users {off+8}'))
            return '👥 Игроки · выбери ID или найди игрока',[('🔎 Поиск по ID','find')]+items+BACK
        if cmd=='find':return ask('Отправь Telegram ID игрока.','find')
        if cmd=='user':
            uid=int(arg)
            s=player(uid)
            n,c,p=sql('select count(*),sum(cost),sum(prize) from rounds where uid=?',(uid,)).fetchone()
            paid=sql('select sum(amount) from payments where uid=?',(uid,)).fetchone()[0]
            info=f"Игрок {uid}\nЗаходил {stamp(s.get('active'))} МСК\nБаланс {s['balance']} 🍌 · куплено {paid or 0} ⭐\nПартий {n} · ставки {c or 0} · выплаты {p or 0}"
            items=[('💰 Изменить баланс','balance '+arg),('Разблокировать' if s.get('blocked') else 'Блокировать','block '+arg)] if not self.allowed(uid) or owner else []
            return info,items+[('Игроки','users')]+BACK
        if cmd=='balance':return ask('Отправь сумму со знаком и причину одной строкой. Например, +50 Исправление начисления.','balance '+arg)
        if cmd=='block':
            value=not player(int(arg)).get('blocked')
            return confirm(('Заблокировать ' if value else 'Разблокировать ')+arg+'?',dict(cmd='block',id=arg,value=value))
        if cmd=='games':
            return '🎮 Игры и шансы\n🟢 Включена · ⚪ На паузе\nДля начатых партий сохраняются прежние правила.',[(('⚪ ' if k in cfg['disabled'] else '🟢 ')+v.split(' ',1)[1],'game '+k) for k,v in names.items()]+BACK
        if cmd=='game':
            on=arg not in cfg['disabled']
            items=[('Выключить' if on else 'Включить','toggle '+arg)]
            if arg in ODDS:items.append(('🎮 Изменить шансы','odds '+arg))
            return names[arg]+(' · включена' if on else ' · на паузе')+'\n\n'+description(arg,cfg['odds'])+expected(arg,cfg['odds']),items+[('‹ Все игры','games')]+BACK
        if cmd in ('toggle','odds'):
            enabled=arg not in cfg['disabled']
            payload=dict(cmd='game',game=arg,revision=cfg['revision'],enabled=not enabled,values=cfg['odds'].get(arg))
            if cmd=='toggle':return confirm(('Отключить ' if enabled else 'Включить ')+names[arg]+'?',payload)
            new['cfg']=dict(payload,enabled=enabled)
            return ask('Введи целые проценты через пробел в сумме 100.\n\n'+'  /  '.join(LABELS[arg])+'\nСейчас '+' '.join(map(str,payload['values'])),'odds')
        if cmd=='admins' and owner:
            second=self.second()
            return f'🔑 Владельцы · {", ".join(map(str,sorted(self.owners)))}\nВторой админ · {second or "не назначен"}\n\nВторой админ видит статистику, платежи, игроков, меняет балансы, игры и шансы, управляет рассылками. Назначение админов и выгрузки доступны только владельцам.',([('Удалить администратора','remove')] if second else [('🔑 Добавить администратора','add')])+BACK
        if cmd=='add' and owner:return ask('Пришли числовой Telegram ID. Будущий администратор должен отправить боту /start и узнать свой ID через /id.','add')
        if cmd=='remove' and owner:return confirm(f'Отозвать права у {self.second()}?',dict(cmd='role',id=0,expected=self.second()))
        if cmd=='mail':
            return '📣 Рассылки\nВыбери аудиторию. Отписавшиеся и заблокированные исключены.',[(v,'compose '+k) for k,v in GROUPS.items()]+[('📋 История','history')]+BACK
        if cmd=='compose':return ask('Отправь текст до 1800 символов. Далее будет предпросмотр.','compose '+arg)
        if cmd=='history':
            rows=sql("""select id,body,state,count(uid),sum(status='sent'),sum(status='error') from campaigns left join deliveries on id=cid group by id order by id desc limit 12""").fetchall()
            status={'paused':'пауза','done':'готово','sending':'в очереди','demo':'демо'}
            return '📣 История\n'+'\n'.join(f'№{i} · {status[state]} · {ok}/{n} · ошибок {err}\n{body[:50]}' for i,body,state,n,ok,err in rows),[(('Пауза' if state=='sending' else 'Продолжить')+f' №{i}',f'pause {i} {state}') for i,_,state,*_ in rows if state in ('sending','paused')]+[('‹ Рассылки','mail')]+BACK
        if cmd=='pause':
            cid,state=arg.split()
            return confirm(f'Изменить статус рассылки №{cid}?',dict(cmd='pause',id=cid,pause=state=='sending'))
        if cmd=='picture' and owner:
            new['doc']=('description.png',(ASSETS/'description.png').read_bytes())
            return 'В @BotFather открой /mybots → свой бот → Edit Bot → Edit Description Picture. Отправь картинку как фото.',BACK
        if cmd=='tools':
            return '🛠 Инструменты\nФайлы содержат данные игроков. Храни их в закрытом месте.',([('Скачать БД','backup'),('Партии CSV','csv'),('🍌 Картинка описания','picture')] if owner else [])+[('🛠 Проверить БД','check')]+BACK
        if cmd=='check':return 'SQLite · '+sql('pragma integrity_check').fetchone()[0],BACK
        if cmd=='log':return '📋 Журнал · МСК\n'+'\n'.join(f'{stamp(t)} · {msg[:135]}' for t,msg in sql('select ts,action from audit order by rowid desc limit 20')),BACK
        if cmd in ('backup','csv') and owner:return confirm('Отправить файл в этот личный чат Telegram? Он содержит данные игроков.',dict(cmd=cmd))
        if cmd=='input':
            kind,_,arg=prev['input'].partition(' ')
            if kind=='contact':
                if not owner:raise ValueError('Только владелец.')
                match=re.fullmatch(r'@?([a-zA-Z][a-zA-Z0-9_]{3,30}[a-zA-Z0-9])',text.strip())
                if not match:
                    return ask('Введи @username от 5 до 32 символов без ссылки. Используй латинские буквы, цифры и подчёркивания.','contact')
                target='@'+match[1]
                old=self.store.support
                return confirm(f'👤 Заменить {old} на {target}? Проверь, что аккаунт принадлежит поддержке.',dict(cmd='contact',old=old,target=target))
            if kind=='reply':
                return confirm(f'Ответ на №{arg}\n{text}',dict(cmd='ticket',id=arg,status='answered',answer=text))
            if kind in ('add','find'):
                if not text.isascii() or not text.isdecimal() or len(text)>16:raise ValueError('Нужен числовой ID.')
                uid=int(text)
                s=player(uid)
                if kind=='find':return self.page(u,'user '+str(uid),'',prev,new)
                if not owner or uid in self.owners or self.second() or s.get('blocked'):raise ValueError('Назначение недоступно.')
                return confirm(f'Выдать права администратора ID {uid}? Он сможет менять балансы, шансы и отправлять рассылки.',dict(cmd='role',id=uid,expected=0))
            if kind=='odds':
                v=list(map(int,text.split()))
                payload=prev['cfg']
                k=payload['game']
                if len(v)!=len(ODDS[k]) or min(v)<0 or sum(v)!=100:raise ValueError('Проверь количество значений и сумму 100%.')
                payload['values']=v
                return confirm('Применить для всех новых партий?\n'+description(k,{k:v})+expected(k,{k:v}),payload)
            if kind=='balance':
                amount,_,reason=text.partition(' ')
                if not reason.strip():raise ValueError('Добавь причину.')
                return confirm(f'Изменить баланс {arg} на {int(amount):+} 🍌?\n'+reason[:150],dict(cmd='balance',id=arg,delta=int(amount),reason=reason))
            if kind=='compose':
                n=len(list(segment(db,arg)))
                if not n or len(text)>1800:raise ValueError('Нет получателей или слишком длинное сообщение.')
                return confirm(f'📣 {GROUPS[arg]} · получателей {n}\n\n{text}\n\n/stop — отключить рассылки\n\nПоставить в очередь?',dict(cmd='mail',body=text,segment=arg,count=n))
        if cmd=='yes':
            a=prev['confirm']
            if a['cmd']=='contact':
                if not owner:raise ValueError('Только владелец.')
                with db:
                    if self.store.support!=a['old']:raise ValueError('Контакт уже изменился. Открой раздел заново.')
                    sql("REPLACE INTO settings VALUES('support_username',?)",(a['target'],))
                    sql('INSERT INTO audit VALUES(?,?)',(now(),f"{u} · Поддержка {a['old']} → {a['target']}"))
                return '👤 Контакт поддержки обновлён · '+self.store.support,BACK
            if a['cmd']=='ticket':
                tickets.resolve(self.store,u,a['id'],a['status'],a['answer'],owner,a.get('expected','open'))
                if a['status']!='answered':return tickets.STATUS[a['status']],[('Выводы','cash')]+BACK
                return 'Тикет обработан.',[('Очередь','queue')]+BACK
            if a['cmd']=='role' and owner:
                if self.second()!=a['expected']:raise ValueError('Список администраторов изменился.')
                self.sessions.pop(self.second(),None)
                with db:
                    sql("replace into settings values('second_admin',?)",(str(a['id']),))
                    sql('insert into audit values(?,?)',(now(),f"{u} · второй админ {a['expected']} → {a['id']}"))
                return 'Права обновлены. Для входа используй /admin.',[('Администраторы','admins')]+BACK
            if a['cmd'] in ('backup','csv') and owner:
                if a['cmd']=='backup':
                    copy=sqlite3.connect(':memory:')
                    db.backup(copy)
                    raw=copy.serialize()
                    copy.close()
                    ext='sqlite3'
                else:
                    out=io.StringIO()
                    writer=csv.writer(out,delimiter=';')
                    writer.writerow(['ID','Игра','Ставка','Выплата','Unix'])
                    writer.writerows(sql('select * from rounds order by ts desc'))
                    raw=out.getvalue().encode('utf-8-sig')
                    ext='csv'
                if len(raw)>49_000_000:raise ValueError('Файл больше 49 МБ. Используй локальную копию.')
                new['doc']=(f'banana-{now()}.'+ext,raw)
                with db:sql('insert into audit values(?,?)',(now(),f'{u} · подготовлен {ext}'))
                return 'Файл подготовлен.',BACK
            if a['cmd'] in ('block','balance') and not owner and self.allowed(int(a['id'])):raise ValueError('Недостаточно прав.')
            change(self.store,a,u,self.demo)
            return ('Демо · никто не получил сообщение.' if self.demo and a['cmd']=='mail' else '✅ Сохранено.'),BACK
        return 'Недостаточно прав.',BACK
