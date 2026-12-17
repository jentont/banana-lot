from games import names, ODDS
import time,json
def now():return int(time.time())
def segment(db,key):
    paid={u for u, in db.execute('select distinct uid from payments')}
    for u,j in db.execute('select id,data from users'):
        s=json.loads(j)
        if s.get('blocked') or s.get('optout'):continue
        if key=='all' or key=='paid' and u in paid or key=='week' and s.get('active',0)>=now()-604800:yield u
def change(store,a,actor,demo=False):
    db=store.db
    def audit(msg):db.execute('insert into audit values(?,?)',(now(),str(actor)+' · '+msg))
    cmd=a['cmd']
    with db:
        db.execute('BEGIN IMMEDIATE')
        if cmd=='game':
            cfg=store.config()
            k=a['game']
            if k not in names or cfg['revision']!=a['revision']:raise ValueError('Версия устарела. Обновите данные.')
            if k in ODDS:
                v=a['values']
                if len(v)!=len(ODDS[k]) or any(type(x)!=int or not 0<=x<=100 for x in v) or sum(v)!=100:raise ValueError('Нужны целые проценты в сумме 100.')
                cfg['odds'][k]=v
            cfg['disabled']=[x for x in names if (not a['enabled'] if x==k else x in cfg['disabled'])]
            cfg['revision']+=1
            db.execute("replace into settings values('games',?)",(json.dumps(cfg),))
            audit(names[k]+(' включена' if a['enabled'] else ' выключена')+' · '+str(cfg['odds'].get(k,'')))
        elif cmd in ('balance','block'):
            u=int(a['id'])
            if not db.execute('select 1 from users where id=?',(u,)).fetchone():raise ValueError('Нет игрока')
            s=store.load(u)
            if cmd=='balance':
                delta=a['delta']
                if type(delta)!=int or not 0<abs(delta)<=1000000 or s['balance']+delta<0 or not a['reason'].strip():raise ValueError('Проверьте сумму и причину.')
                s['balance']+=delta
                audit(f"{u} · {delta:+} 🍌 · "+a['reason'][:150])
            else:
                s['blocked']=bool(a['value'])
                audit(f"{u} · "+('заблокирован' if s['blocked'] else 'разблокирован'))
            store.save(u,s)
        elif cmd=='mail':
            body=a['body'].strip()
            ids=list(segment(db,a['segment']))
            if not 1<=len(body)<=1800 or not ids or len(ids)!=a['count']:raise ValueError('Проверьте текст и обновите получателей.')
            if db.execute('select 1 from campaigns where body=? and ts>?',(body,now()-60)).fetchone():raise ValueError('Это сообщение уже добавлено.')
            cid=db.execute('insert into campaigns(body,segment,ts,state) values(?,?,?,?)',(body,a['segment'],now(),'demo' if demo else 'sending')).lastrowid
            db.executemany('insert into deliveries values(?,?,?)',[(cid,u,'sent' if demo else 'pending') for u in ids])
            audit(f'Рассылка №{cid} · {len(ids)} получателей')
        elif cmd=='pause':
            state='paused' if a['pause'] else 'sending'
            db.execute("update campaigns set state=? where id=? and state in ('paused','sending')",(state,int(a['id'])))
            audit('Рассылка '+str(a['id'])+' · '+state)
        else:raise ValueError('Неизвестная операция')

