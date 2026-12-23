"""Ticket operations run inside the caller's SQLite transaction."""
import time

SCHEMA="""
CREATE TABLE IF NOT EXISTS withdrawal_alerts(
 id INTEGER PRIMARY KEY, ticket INTEGER NOT NULL, chat INTEGER NOT NULL,
 kind TEXT NOT NULL, event TEXT NOT NULL, mid INTEGER,
 attempts INTEGER NOT NULL DEFAULT 0, due INTEGER NOT NULL DEFAULT 0,
 UNIQUE(ticket,chat,kind,event));
CREATE INDEX IF NOT EXISTS alerts_ready ON withdrawal_alerts(due,id) WHERE due>=0;
CREATE TABLE IF NOT EXISTS approvals(ticket INTEGER PRIMARY KEY,actor INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tickets(
 id INTEGER PRIMARY KEY, uid INTEGER NOT NULL, body TEXT NOT NULL,
 amount INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'open',
 answer TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ticket_owner ON tickets(uid,id);
CREATE INDEX IF NOT EXISTS ticket_state ON tickets(status,id);
"""
STATUS={'approved':'Одобрено · ожидает выдачи','open':'В очереди','answered':'Ответ получен','paid':'Выдано','rejected':'Отклонено'}
BACK=[('Мои тикеты','tickets'),('Меню','start')]

def enqueue(store,tid,uid,status):
    # Part of the ticket transaction. Delivery only runs after control returns to asyncio.
    recipients=[] if status=='open' else [(uid,'player')]
    recipients.extend((owner,'owner') for owner in sorted(store.owners))
    store.db.executemany('INSERT INTO withdrawal_alerts(ticket,chat,kind,event) VALUES(?,?,?,?)',
                         [(tid,chat,kind,status) for chat,kind in recipients])
    store.alert_ready.set()

def user_page(store,u,s,cmd,arg):
    sql=store.db.execute
    if cmd=='tickets':
        items=[('Написать в поддержку','support')]
        if store.withdrawals:items.append(('Заявка на вывод','withdraw'))
        rows=sql('SELECT id,status FROM tickets WHERE uid=? ORDER BY amount>0 AND status IN (\'open\',\'approved\') DESC,id DESC LIMIT 12',(u,))
        items.extend((f'№{i} · {STATUS[status]}',f'ticket {i}') for i,status in rows)
        return 'Последние обращения · ответы доступны здесь.\n👤 Поддержка '+store.support,items+[('Меню','start')],None
    if cmd=='ticket':
        row=sql('SELECT body,status,answer FROM tickets WHERE uid=? AND id=?',(u,arg)).fetchone()
        if not row:raise ValueError('Тикет не найден.')
        body,status,answer=row
        return f'№{arg} · {STATUS[status]}\n{body}\n{answer}',BACK,None
    if cmd in ('support','withdraw'):
        if cmd=='withdraw' and not store.withdrawals:raise ValueError('Вывод отключён.')
        if cmd=='withdraw' and s['balance']<500:
            return f"Доступно {s['balance']} 🍌. Минимум для вывода — 500 🍌.",BACK,None
        s['form']=cmd
        prompt=f'👤 Поддержка {store.support}\nОпиши проблему одним сообщением до 600 символов. Не отправляй ключи и пароли.'
        if cmd=='withdraw':prompt=f"Доступно {s['balance']} 🍌. "+'Укажи сумму от 500 🍌. Сумма будет зарезервирована до ручного решения владельца. При отказе она вернётся на баланс.'
        return prompt,BACK,None
    if cmd in ('submit','reserve'):
        if cmd=='reserve':
            kind='withdraw'
            arg=str(s.pop('reserve',0))
        else:
            kind=s.pop('pending',None)
        if kind not in ('support','withdraw'):raise ValueError('Открой тикеты заново.')
        amount=0
        if kind=='withdraw':
            if not store.withdrawals or not arg.isascii() or not arg.isdigit() or len(arg)>16 or not 500<=int(arg)<=s['balance']:
                raise ValueError('Проверь баланс и сумму от 500 🍌.')
            amount=int(arg)
            if cmd=='submit':
                s['reserve']=amount
                return (f"Вывести {amount} 🍌? Останется {s['balance']-amount} 🍌. Выдача вручную через {store.support}.",
                        [('Подтвердить','reserve'),('Отмена','tickets')],None)
            arg=f'Вывод {amount} 🍌'
            s['balance']-=amount
        if not 1<=len(arg)<=600:raise ValueError('Нужно от 1 до 600 символов.')
        if sql("SELECT count(*) FROM tickets WHERE uid=? AND status IN ('open','approved')",(u,)).fetchone()[0]>=3:
            raise ValueError('Уже есть три открытых обращения.')
        tid=sql('INSERT INTO tickets(uid,body,amount,created) VALUES(?,?,?,?)',(u,arg,amount,int(time.time()))).lastrowid
        if amount:enqueue(store,tid,u,'open')
        return f'Заявка №{tid} принята. Ответ появится в разделе «Тикеты».',BACK,None

def resolve(store,actor,tid,status,answer,owner,expected='open'):
    with store.db:
        sql=store.db.execute
        sql('BEGIN IMMEDIATE')
        row=sql("SELECT uid,amount,status FROM tickets WHERE id=?",(tid,)).fetchone()
        if not row or row[2]!=expected:raise ValueError('Статус изменился. Обнови очередь.')
        uid,amount,current=row
        if amount:
            if not owner:raise ValueError('Только владелец.')
            if current=='open' and status=='approved':
                sql('INSERT INTO approvals VALUES(?,?)',(tid,actor))
            elif current=='approved' and status in ('paid','rejected'):
                if not sql('SELECT 1 FROM approvals WHERE ticket=? AND actor=?',(tid,actor)).fetchone():
                    raise ValueError('Выдачу завершает владелец, который одобрил заявку.')
            elif not (current=='open' and status=='rejected'):
                raise ValueError('Недоступное действие.')
        elif current!='open' or status!='answered' or not 1<=len(answer.strip())<=600:
            raise ValueError('Нужен ответ до 600 символов.')
        sql("UPDATE tickets SET status=?,answer=? WHERE id=?",(status,answer,tid))
        s=store.load(uid)
        if status=='rejected':s['balance']+=amount
        if amount:enqueue(store,tid,uid,status)
        else:s['notice']=f'Тикет №{tid} · {STATUS[status]} · /tickets'
        store.save(uid,s)
        sql('INSERT INTO audit VALUES(?,?)',(int(time.time()),f'{actor} · тикет {tid} · {status} · {amount}'))
