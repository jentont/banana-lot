import asyncio
import tickets
import promos
import testnet_pay
import json, sqlite3, time, secrets
from datetime import datetime, timezone, timedelta
from games import ODDS, description, names, rules, choices, deal, advance, mine_value, score, tower_value

PACKS=(10,50,100,500,1000)
DEFAULT_SUPPORT='@rifonv'
HOME=[('🏠 Меню','start'),('💰 Баланс','balance')]
MENU=[('🎰 Выбрать игру','games'),('📅 Бонусы','bonus'),('⭐ Пополнить','shop'),('👤 Мой профиль','profile')]
CATALOG=[(v,k) for k,v in names.items()]+HOME[:1]
BONUS=[('📅 Получить 10 🍌','daily'),('🎰 Бесплатный спин','spin'),('🎁 Промокод','promo')]+HOME[:1]
PROFILE=[('Вывод','withdraw'),('🏆 Лидеры','leaders'),('💬 Тикеты','tickets'),('💰 Баланс','balance'),('Последняя игра','last'),('👤 Друзья','ref'),('🏆 Турнир','top'),('🍌 Эмодзи','emoji'),('Правила','help'),('Условия','terms')]+HOME[:1]
TERMS='1 ⭐ = 1 🍌. Бананы действуют в игре, заявки на ручной вывод от 500 🍌 через /withdraw. Ставка списывается при старте. Выплата включает ставку. Покупая, принимаешь эти условия. Вопросы и возвраты — {support}'

POLICY="""Условия Banana Lot · редакция 2

18+ там, где разрешено. Есть бесплатная игра. Ручной вывод от 500 🍌. Сумма резервируется до выдачи или возвращается при отказе. Способ и условия выдачи уточни у {support} до покупки. Автоматической конвертации в Stars нет.

За 1 ⭐ начисляется 1 🍌 после подтверждения Telegram. Поддержка и запросы на возврат — {support} или /paysupport. Приложи чек и ID операции. Не отправляй пароли и коды.

Ставка списывается при старте партии. Можно потерять всю ставку. Условия показаны до начала. Изменения действуют для новых партий. /resume продолжает активную игру. Запрещены читы, автоматическая игра и злоупотребление бонусами. При нарушении возможна блокировка.

Бот хранит Telegram ID, баланс, историю партий, платежей и действий для работы сервиса. Вопросы о данных и удалении аккаунта — {support}. /stop отключает рассылки. /help — правила."""
class Store:
    def __init__(self,path,owners=()):
        self.owners=frozenset(owners)
        self.alert_ready=asyncio.Event()
        self.db=sqlite3.connect(path)
        self.withdrawals=True
        self.db.executescript(tickets.SCHEMA)
        self.db.executescript(promos.SCHEMA)
        self.testnet_file=None
        self.db.executescript(testnet_pay.SCHEMA)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,data TEXT);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,uid INTEGER,amount INTEGER,status TEXT);
        CREATE TABLE IF NOT EXISTS payments(id TEXT PRIMARY KEY,uid INTEGER,amount INTEGER,invoice TEXT);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS tournament(day TEXT,uid INTEGER,points INTEGER,paid INTEGER DEFAULT 0,PRIMARY KEY(day,uid));
        CREATE TABLE IF NOT EXISTS rounds(uid INTEGER,game TEXT,cost INTEGER,prize INTEGER,ts INTEGER);
        CREATE INDEX IF NOT EXISTS round_time ON rounds(ts);
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT);
        CREATE TABLE IF NOT EXISTS audit(ts INTEGER,action TEXT);
        CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY,body TEXT,segment TEXT,ts INTEGER,state TEXT);
        CREATE TABLE IF NOT EXISTS deliveries(cid INTEGER,uid INTEGER,status TEXT,PRIMARY KEY(cid,uid));
        CREATE INDEX IF NOT EXISTS todo ON deliveries(status,cid);
        CREATE TABLE IF NOT EXISTS receipts(charge TEXT PRIMARY KEY,ts INTEGER);
        """)
    @property
    def support(self):
        row=self.db.execute("SELECT v FROM settings WHERE k='support_username'").fetchone()
        return row[0] if row else DEFAULT_SUPPORT

    @property
    def terms(self):
        return TERMS.format(support=self.support)

    @property
    def policy(self):
        return POLICY.format(support=self.support)

    def config(self):
        row=self.db.execute("SELECT v FROM settings WHERE k='games'").fetchone()
        cfg=json.loads(row[0]) if row else dict(odds=ODDS.copy(),disabled=[],revision=0)
        cfg['disabled']=[k for k in cfg['disabled'] if k in names]
        cfg['odds']={k:cfg['odds'].get(k,v) for k,v in ODDS.items()}
        return cfg

    def load(self,u):
        row=self.db.execute('SELECT data FROM users WHERE id=?',(u,)).fetchone()
        if row:
            user=json.loads(row[0])
            r=user.get('round')
            if r and not r.get('version'):r['legacy']=True
            return user
        return dict(balance=0,streak=0,nonce='',round=None)
    def save(self,u,s):
        self.db.execute('REPLACE INTO users VALUES(?,?)',(u,json.dumps(s)))
    def check(self,u,key,amount,currency):
        if currency!='XTR' or self.load(u).get('blocked') or self.load(u).get('policy')!=2:
            return False
        with self.db:
            return bool(self.db.execute("UPDATE orders SET status='approved' WHERE id=? AND uid=? AND amount=? AND status='new'",(key,u,amount)).rowcount)
    def credit(self,u,key,amount,currency,charge):
        with self.db:
            if self.db.execute('SELECT 1 FROM payments WHERE id=?',(charge,)).fetchone():
                return 'Этот платёж уже зачислен.'
            if currency!='XTR' or not self.db.execute("UPDATE orders SET status='paid' WHERE id=? AND uid=? AND amount=? AND status='approved'",(key,u,amount)).rowcount:
                return 'Не удалось сверить платёж. Отправь чек '+self.support
            self.db.execute('INSERT INTO payments VALUES(?,?,?,?)',(charge,u,amount,key))
            self.db.execute('INSERT INTO receipts VALUES(?,?)',(charge,int(time.time())))
            s=self.load(u)
            s['balance']+=amount
            self.save(u,s)
            if s.get('ref'):
                a=self.load(s['ref'])
                a['balance']+=amount//10
                a['earned']=a.get('earned',0)+amount//10
                self.save(s['ref'],a)
            return f"⭐ Зачислено {amount} 🍌. Баланс {s['balance']} 🍌"
    def close_weekends(self,today):
        for day, in self.db.execute('SELECT DISTINCT day FROM tournament WHERE day<? AND paid=0',(today,)).fetchall():
            uid=self.db.execute('SELECT uid FROM tournament WHERE day=? ORDER BY points DESC,uid LIMIT 1',(day,)).fetchone()[0]
            a=self.load(uid)
            a['balance']+=1000
            a['notice']='🏆 Ты победил в турнире! Начислено 1 000 🍌.'
            self.save(uid,a)
            self.db.execute('UPDATE tournament SET paid=1 WHERE day=?',(day,))
    async def handle_online(self,u,action,event,username,nonce=None):
        result=self.handle(u,action,event,username,nonce)
        if result and result[2]=='sandbox':
            text,buttons=await testnet_pay.screen(self,u,action)
            return text,buttons,'shop',result[3]
        return result

    def handle(self,u,action,event,username,nonce=None):
        with self.db:
            if not self.db.execute('INSERT OR IGNORE INTO events VALUES(?)',(event,)).rowcount:
                return
            today=datetime.now(timezone(timedelta(hours=3))).date()
            self.close_weekends(today.isoformat())
            s=self.load(u)
            if nonce is not None and nonce!=s['nonce']:
                return ('Эта кнопка устарела. Открой /start или используй последнее сообщение.',[],None,'')
            if action.startswith('play ') and s.get('economy')!=2:
                return 'Правила обновлены. Открой /games.',HOME,None,s['nonce']
            s['economy']=2
            s['nonce']=secrets.token_hex(5)
            s['active']=int(time.time())
            s.setdefault('joined',s['active'])
            if not s.get('seen'):
                s['seen']=True
                if action.startswith('start ref_') and action[10:].isascii() and action[10:].isdigit() and len(action)<=28:
                    parent=int(action[10:])
                    if parent!=u and self.load(parent).get('seen'):
                        s['ref']=parent
            end=(today+timedelta(days=6-today.weekday())).isoformat()
            text,buttons,asset=self.page(u,s,action,username,end,today.weekday()>=5)
            if u in self.owners and action in ('shop','balance') and asset=='':
                buttons=[('💳 Crypto Pay · Testnet','sandbox')]+buttons
            if 'notice' in s and asset!='invoice':
                text=s.pop('notice')+'\n'+text
            self.save(u,s)
            return text,buttons,asset,s['nonce']

    def page(self,u,s,action,username,end,weekend):
        s.pop('reveal',None)
        form=s.pop('form',None)
        if action!='reserve':s.pop('reserve',None)
        cmd,*args=action.split()
        if cmd=='submit':s['pending']=form
        bal=f"💰 {s['balance']} 🍌 · Серия {s['streak']}"
        now=int(time.time())
        cfg=self.config()
        if cmd in ('stop','subscribe'):
            s['optout']=cmd=='stop'
            return ('Рассылки отключены. /subscribe — включить.' if s['optout'] else 'Рассылки включены. /stop — отключить.'),HOME,None
        if cmd not in ('help','terms','paysupport') and s.get('blocked') and not (s.get('round') and cmd in ('resume','move','start')):
            return 'Доступ приостановлен. Поддержка '+self.support,[],None
        if cmd in ('sandbox','testbuy','testcheck') and u in self.owners:
            return '',[],'sandbox'
        if cmd=='promo' or (cmd=='submit' and form=='promo'):
            s.pop('pending',None)
            if not args:
                s['form']='promo'
                return '🎁 Введи промокод',[('📅 Бонусы','bonus')],None
            message=promos.redeem(self.db,u,s,' '.join(args),now)
            return message+f"\n💰 Баланс {s['balance']} 🍌",[('🎁 Другой код','promo'),('📅 Бонусы','bonus')],None
        if cmd in ('tickets','ticket','support','withdraw','submit','reserve'):
            return tickets.user_page(self,u,s,cmd,action.partition(' ')[2].strip())
        if not s.get('round'):
            target=args[0] if cmd=='play' and args else cmd
            if target in cfg['disabled']:
                return 'Игра временно недоступна.',HOME,None
            if cmd=='play' and s.get('revision',0)!=cfg['revision']:
                return 'Условия изменились. Проверь шансы перед игрой.',[('Открыть игру',target)]+HOME,None
        s['revision']=cfg['revision']
        odds=cfg['odds']
        if cmd in ('games','bonus','profile') and not s.get('round'):
            if cmd=='games':
                available=[b for b in CATALOG if b[1] not in cfg['disabled']]
                if 'slots' not in cfg['disabled']:available.insert(-1,('🎰 Джекпот','jackpot'))
                return ('Выбери игру' if len(available)>1 else 'Все игры на паузе')+'\n'+bal,available,None
            if cmd=='profile':
                return 'Мой профиль\n'+bal,PROFILE,None
            return '🎁 Бонусы\n📅 10 🍌 и один бесплатный спин на 30 🍌 каждые 24 часа. Забирай отдельно.',BONUS,None
        if cmd=='terms':
            return self.policy,HOME,None
        if cmd in ('help','paysupport'):
            return self.terms+'\nСтавки 10–10 000 🍌. /dice 50 — пример. /daily — 10 🍌 каждые 24 ч. Серия побед не меняет выплату. Округление вниз. /last — прошлый результат. /resume — продолжить.',HOME,None
        if cmd=='last':
            return s.get('last','Игр пока нет.')+'\n'+bal,HOME,None
        if cmd=='emoji':
            return '🍌 BANANA LOT · Yellow Pack',HOME,None
        if cmd=='ref':
            return f"👤 Приглашай друзей и получай 10% от покупок в бананах. Начислено {s.get('earned',0)} 🍌\nhttps://t.me/{username}?start=ref_{u}",HOME,None
        if cmd=='jackpot':
            rows=self.db.execute("SELECT uid,prize FROM rounds WHERE game='slots' AND prize=50*CASE WHEN cost=0 THEN 30 ELSE cost END ORDER BY rowid DESC LIMIT 5")
            wins=[('Ты' if uid==u else 'Игрок '+str(uid)[-4:])+f' · {prize} 🍌' for uid,prize in rows]
            buttons=[] if 'slots' in cfg['disabled'] else [('🎰 Слоты','slots')]
            return '🎰 Джекпот · 777\n'+rules['slots']+'\n\nПоследние джекпоты\n'+'\n'.join(wins or ['Пока нет победителей.']),buttons+HOME,'slots'
        if cmd=='leaders':
            rows=self.db.execute('SELECT uid,count(*) FROM rounds WHERE prize>cost GROUP BY uid ORDER BY 2 DESC,uid LIMIT 10')
            lines=[f"{i}. {'Ты' if uid==u else 'Игрок '+str(uid)[-4:]} · {wins}" for i,(uid,wins) in enumerate(rows,1)]
            return '🏆 Топ-10 за всё время · прибыльные партии\n'+'\n'.join(lines or ['Пока нет побед.']),[('Турнир','top')]+HOME,None
        if cmd=='top':
            rows=self.db.execute('SELECT uid,points FROM tournament WHERE day=? ORDER BY points DESC,uid LIMIT 10',(end,))
            return '🏆 Сб–Вс, Москва. За каждую прибыльную игру — 1 очко. Первое место получает 1 000 🍌. При равенстве выигрывает меньший ID.\n'+'\n'.join(f"{i}. {'Ты' if user==u else 'Игрок '+str(user)[-4:]} · {pts}" for i,(user,pts) in enumerate(rows,1)),[('Лидеры','leaders')]+HOME,None
        if cmd in ('balance','shop'):
            return bal+'\n'+self.terms,[(f'⭐ {n}',f'buy {n}') for n in PACKS]+[('Вывод','withdraw'),('📅 Бонус','daily')]+HOME[:1],''
        if cmd in ('buy','accept') and args and args[0] in map(str,PACKS):
            if s.get('policy')!=2:
                if cmd!='accept' or s.get('offer')!='v2:'+args[0]:
                    s['offer']='v2:'+args[0]
                    return self.policy+'\n\nВыбрано '+args[0]+' ⭐. Открыть счёт?',[('Мне есть 18, условия принимаю','accept '+args[0]),('Отмена','start')],None
                s.update(policy=2,accepted=now)
                s.pop('offer',None)
            key=secrets.token_hex(16)
            self.db.execute("INSERT INTO orders VALUES(?,?,?,'new')",(key,u,int(args[0])))
            return key,int(args[0]),'invoice'
        if cmd=='daily':
            wait=s.get(cmd,0)+86400-now
            if wait>0:
                return f'📅 До бонуса {(wait+59)//60} мин.\n'+bal,HOME,None
            s[cmd]=now
            s['balance']+=10
            return f"📅 +10 🍌 · Баланс {s['balance']} 🍌",HOME,None
        outcome=None
        if s.get('round'):
            if cmd=='move' and args:
                outcome=advance(s['round'],args[0])
        elif cmd in ('spin','free'):
            wait=s.get('free_spin',0)+86400-now
            back=[('📅 Бонусы','bonus')]+HOME[:1]
            if wait>0:return f'📅 До спина {(wait+59)//60} мин.',back,None
            available=[k for k in ('slots','lucky') if k not in cfg['disabled']]
            if cmd=='spin':
                buttons=[(names[k],'free '+k) for k in available]
                title='🎁 Один спин на 30 🍌 без списания. Выбери игру.' if buttons else 'Обе игры на паузе.'
                return title,buttons+back,None
            if len(args)!=1 or args[0] not in available:
                raise ValueError('Игра недоступна.')
            outcome=deal(s,args[0],30,'go' if args[0]=='slots' else '1',free=True,odds=odds)
            s['free_spin']=now
        elif cmd in names:
            if args:
                if not args[0].isascii() or not args[0].isdigit() or len(args[0])>5 or not 10<=int(args[0])<=10000:
                    raise ValueError('Ставка от 10 до 10 000 🍌.')
                bet=int(args[0])
                buttons=[(label,f'play {cmd} {bet} {v}') for label,v in choices(cmd)]
                return f'{names[cmd]} · {bet} 🍌\n{description(cmd,odds)}\n{bal}',buttons+HOME,cmd
            return f'{names[cmd]}\n{description(cmd,odds)}\n{bal}\nВыбери ставку или отправь /{cmd} 25',[(f'{n} 🍌',f'{cmd} {n}') for n in (10,50,100,500,1000,10000)]+HOME,cmd
        elif cmd=='play' and len(args)==3 and args[0] in names:
            outcome=deal(s,args[0],int(args[1]),args[2],odds=odds)
        else:
            return f"Баланс   {s['balance']:,} 🍌    ·    Серия побед   {s['streak']}".replace(',',' '),MENU,'start'
        r=s['round']
        game,bet=r['game'],r['bet']
        if outcome is None:
            if game=='tower':
                n=len(r['path'])
                buttons=[(f'🏠 {i+1}',f'move {i}') for i in range(3)]
                if n:buttons.append((f'Забрать {tower_value(r,n)} 🍌','move take'))
                return f'Этаж {n+1}/8 · шанс 2 из 3 · далее {tower_value(r,n+1)} 🍌',buttons,'tower'
            if game=='mines':
                buttons=[('🍌' if i in r['opened'] else '▫️',f'move {i}') for i in range(25)]
                if r['opened']:
                    buttons.append((f'💰 Забрать {mine_value(r)} 🍌','move take'))
                left=25-len(r['opened'])
                progress=f"Открыто {len(r['opened'])} · шанс безопасного хода {(left-len(r['bombs']))/left:.1%}"
                return progress+'\n'+f"💣 Мин {len(r['bombs'])} · ставка {bet} 🍌\n{rules[game]}",buttons,game
            cards='  '.join('〔'+c+'〕' for c in r['player'])
            return f"🃏 Ставка {bet} 🍌\nТы · {cards}  {score(r['player'])} очк.\nДо 21 осталось {21-score(r['player'])}\nДилер · {r['dealer'][0]} ❓",[('Ещё','move hit'),('Хватит','move stand')],game
        label,prize=outcome
        if game=='mines':
            field=['💥' if str(i)==args[0] and i in r['bombs'] else '💣' if i in r['bombs'] else '🍌' if i in r['opened'] else '▫️' for i in range(25)]
            label+='\n'+'\n'.join(' '.join(field[j:j+5]) for j in range(0,25,5))
        cost=0 if r['free'] else bet
        if prize>cost:
            s['streak']+=1
            if not r.get('version'):prize=prize*min(20,9+s['streak'])//10
            if weekend:
                self.db.execute('INSERT INTO tournament(day,uid,points) VALUES(?,?,1) ON CONFLICT(day,uid) DO UPDATE SET points=points+1',(end,u))
        elif prize<cost:
            s['streak']=0
        self.db.execute('INSERT INTO rounds VALUES(?,?,?,?,?)',(u,game,cost,prize,now))
        s['reveal']={'game':game,'cost':cost,'prize':prize,'value':r.get('reveal')}
        if game=='tower':s['reveal']['path']=r['path']
        if game=='blackjack':
            s['reveal'].update(player=r['player'],dealer=r['dealer'])
        if game=='mines':
            s['reveal'].update(opened=r['opened'],bombs=r['bombs'])
        s['balance']+=prize
        s['round']=None
        asset='win' if prize>cost else 'loss' if prize<cost else None
        s['last']=f"{names[game]} · {label}\nСписано {cost} · Выплата {prize} 🍌 · Итог {prize-cost:+}"
        next_buttons=[('Ещё раз',game)]+HOME
        if r['free']:
            s['last']='🎁 Бесплатный спин · 30 🍌\n'+s['last']
            next_buttons=[('📅 Бонусы','bonus')]+HOME
        if game=='slots':next_buttons.insert(1,('🎰 Джекпот','jackpot'))
        if game=='coin' and 'coin' not in cfg['disabled']:
            next_buttons=[(f'{title} · {bet} 🍌',f'play coin {bet} {value}') for title,value in choices('coin')]+[('Сменить ставку','coin'),('🏠 Меню','start')]
            s['last']+='\nСледующий бросок — новая ставка. Можно закончить через меню.'
        return s['last']+f"\n💰 {s['balance']} 🍌 · Серия {s['streak']}",next_buttons,asset


