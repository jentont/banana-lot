import re
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS promos(
 code TEXT PRIMARY KEY, amount INTEGER, cap INTEGER, expires INTEGER, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS redemptions(
 code TEXT, uid INTEGER, ts INTEGER, PRIMARY KEY(code,uid));
"""
BACK = [('🎁 Промокоды','promos'),('👑 Админка','home')]


def parse(text):
    parts = text.upper().split()
    if (len(parts)!=4 or not re.fullmatch('[A-ZА-ЯЁ0-9_-]{3,24}',parts[0])
            or not all(re.fullmatch('[0-9]{1,6}',s) for s in parts[1:])):
        raise ValueError('Пример: BANANA 30 100 7')
    amount, cap, days = map(int,parts[1:])
    if not (1<=amount<=10000 and 1<=cap<=100000 and 1<=days<=365):
        raise ValueError('Награда 1–10 000, лимит 1–100 000, срок 1–365 дней.')
    return parts[0],amount,cap,days


def redeem(db,u,s,text,now):
    # Store.handle has already acquired the SQLite write lock for this event.
    code=text.strip().upper()
    row=db.execute("""SELECT amount FROM promos WHERE code=? AND enabled=1 AND expires>?
        AND cap>(SELECT count(*) FROM redemptions WHERE code=?)""",(code,now,code)).fetchone()
    if not row:
        return 'Промокод недоступен или закончился.'
    if not db.execute('INSERT OR IGNORE INTO redemptions VALUES(?,?,?)',(code,u,now)).rowcount:
        return 'Этот промокод уже активирован.'
    s['balance']+=row[0]
    return f'🎁 Промокод {code} · +{row[0]} 🍌'


def admin(db,u,action,text,prev,new,stamp):
    now=int(time.time())
    cmd,_,arg=action.partition(' ')
    if cmd=='input':
        code,amount,cap,days=parse(text)
        new['promo']=(code,amount,cap,days)
        return (f'🎁 {code} · {amount} 🍌 × {cap} активаций\nСрок — {days} д. · Всего до {amount*cap} 🍌',
                [('⭐ Создать','publish'),('🏠 Отмена','promos')])
    if cmd=='newpromo':
        new['input']='promo'
        return ('🎁 Введи код, награду в 🍌, лимит активаций и срок в днях.\nНапример: BANANA 30 100 7\nОдин раз на игрока.',
                [('🏠 Отмена','promos')])
    if cmd=='publish':
        code,amount,cap,days=prev['promo']
        try:
            with db:
                db.execute('INSERT INTO promos VALUES(?,?,?,?,1)',(code,amount,cap,now+days*86400))
                db.execute('INSERT INTO audit VALUES(?,?)',(now,f'{u} создал {code} · {amount} × {cap}'))
        except sqlite3.IntegrityError:
            return 'Код уже занят.',BACK
        cmd,arg='details',code
    if cmd=='disablepromo':
        with db:
            db.execute('UPDATE promos SET enabled=0 WHERE code=?',(arg,))
            db.execute('INSERT INTO audit VALUES(?,?)',(now,f'{u} отключил {arg}'))
        cmd='details'
    if cmd=='details':
        amount,cap,end,enabled=db.execute('SELECT amount,cap,expires,enabled FROM promos WHERE code=?',(arg,)).fetchone()
        used=db.execute('SELECT count(*) FROM redemptions WHERE code=?',(arg,)).fetchone()[0]
        status='Отключён' if not enabled else 'Истёк' if now>=end else 'Исчерпан' if used>=cap else 'Активен'
        items=[('🔑 Отключить','disablepromo '+arg)] if status=='Активен' else []
        return (f'🎁 {arg} · {status}\nНаграда {amount} 🍌 · До {stamp(end)} МСК\nАктиваций {used}/{cap} · Выдано {used*amount} 🍌',items+BACK)
    offset=int(arg or 0)
    rows=db.execute('SELECT code FROM promos ORDER BY rowid DESC LIMIT 9 OFFSET ?',(offset,)).fetchall()
    items=[('⭐ Создать промокод','newpromo')]+[('🎁 '+c,'details '+c) for c, in rows[:8]]
    if offset:items.append(('📋 Назад',f'promos {offset-8}'))
    if len(rows)>8:items.append(('📋 Далее',f'promos {offset+8}'))
    return '🎁 Промокоды · Выбери код для статистики',items+[BACK[-1]]
