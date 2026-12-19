"""Ticket operations run inside the caller's SQLite transaction."""
import time

SCHEMA="""
CREATE TABLE IF NOT EXISTS tickets(
 id INTEGER PRIMARY KEY, uid INTEGER NOT NULL, body TEXT NOT NULL,
 amount INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'open',
 answer TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ticket_owner ON tickets(uid,id);
CREATE INDEX IF NOT EXISTS ticket_state ON tickets(status,id);
"""
STATUS={'open':'В очереди','answered':'Ответ получен','paid':'Выдано','rejected':'Отклонено'}
BACK=[('Мои тикеты','tickets'),('Меню','start')]

def user_page(store,u,s,cmd,arg):
    sql=store.db.execute
    if cmd=='tickets':
        items=[('Написать в поддержку','support')]
        if store.withdrawals:items.append(('Заявка на вывод','withdraw'))
        rows=sql('SELECT id,status FROM tickets WHERE uid=? ORDER BY id DESC LIMIT 12',(u,))
        items.extend((f'№{i} · {STATUS[status]}',f'ticket {i}') for i,status in rows)
        return 'Последние обращения · ответы доступны здесь.',items+[('Меню','start')],None
    if cmd=='ticket':
        row=sql('SELECT body,status,answer FROM tickets WHERE uid=? AND id=?',(u,arg)).fetchone()
        if not row:raise ValueError('Тикет не найден.')
        body,status,answer=row
        return f'№{arg} · {STATUS[status]}\n{body}\n{answer}',BACK,None
    if cmd in ('support','withdraw'):
        if cmd=='withdraw' and not store.withdrawals:raise ValueError('Вывод отключён.')
        s['form']=cmd
        prompt='Опиши проблему одним сообщением до 600 символов. Не отправляй ключи и пароли.'
        if cmd=='withdraw':prompt='Укажи сумму от 500 🍌. Сумма будет зарезервирована до ручного решения владельца. При отказе она вернётся на баланс.'
        return prompt,BACK,None
    if cmd=='submit':
        kind=s.pop('pending',None)
        if kind not in ('support','withdraw'):raise ValueError('Открой тикеты заново.')
        amount=0
        if kind=='withdraw':
            if not store.withdrawals or not arg.isascii() or not arg.isdigit() or len(arg)>16 or not 500<=int(arg)<=s['balance']:
                raise ValueError('Проверь баланс и сумму от 500 🍌.')
            amount=int(arg)
            arg=f'Вывод {amount} 🍌'
            s['balance']-=amount
        if not 1<=len(arg)<=600:raise ValueError('Нужно от 1 до 600 символов.')
        if sql("SELECT count(*) FROM tickets WHERE uid=? AND status='open'",(u,)).fetchone()[0]>=3:
            raise ValueError('Уже есть три открытых обращения.')
        tid=sql('INSERT INTO tickets(uid,body,amount,created) VALUES(?,?,?,?)',(u,arg,amount,int(time.time()))).lastrowid
        return f'Заявка №{tid} принята. Ответ появится в разделе «Тикеты».',BACK,None

def resolve(store,actor,tid,status,answer,owner):
    with store.db:
        sql=store.db.execute
        row=sql("SELECT uid,amount FROM tickets WHERE id=? AND status='open'",(tid,)).fetchone()
        if not row:raise ValueError('Тикет уже обработан.')
        uid,amount=row
        if amount and (not owner or status not in ('paid','rejected')):raise ValueError('Только владелец.')
        if not amount and (status!='answered' or not 1<=len(answer.strip())<=600):raise ValueError('Нужен ответ до 600 символов.')
        if not sql("UPDATE tickets SET status=?,answer=? WHERE id=? AND status='open'",(status,answer,tid)).rowcount:
            raise ValueError('Решение уже принято.')
        s=store.load(uid)
        if status=='rejected':s['balance']+=amount
        s['notice']=f'Тикет №{tid} · {STATUS[status]} · /tickets'
        store.save(uid,s)
        sql('INSERT INTO audit VALUES(?,?)',(int(time.time()),f'{actor} · тикет {tid} · {status} · {amount}'))
