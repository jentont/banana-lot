"""Owner sandbox. A paid test invoice is itself the receipt; no wallet writes."""
import asyncio
from decimal import Decimal, InvalidOperation
import re
import secrets
import time

import aiohttp


SCHEMA = """CREATE TABLE IF NOT EXISTS sandbox_invoices(
    payload TEXT PRIMARY KEY, uid INTEGER NOT NULL, invoice INTEGER NOT NULL,
    amount INTEGER NOT NULL, url TEXT NOT NULL, created INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'active')"""
RATE = 80
PACKS = (1, 2, 5, 10)
BACK = [('💰 Пополнить','shop')]


async def api(token, method, **params):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as client:
        async with client.post('https://testnet-pay.crypt.bot/api/'+method,
                               headers={'Crypto-Pay-API-Token':token},
                               json=params, allow_redirects=False) as response:
            data=await response.json()
            if response.status!=200 or data.get('ok') is not True:
                raise ValueError('Testnet API')
            return data['result']


def valid_url(url):
    return isinstance(url,str) and bool(re.fullmatch(
        r'https://t\.me/CryptoTestnetBot\?start=[a-zA-Z0-9_-]+',url,re.I))


def balance(db,uid):
    return RATE*db.execute("""SELECT coalesce(sum(amount),0) FROM sandbox_invoices
        WHERE uid=? AND status='paid'""",(uid,)).fetchone()[0]


async def check(db, token, row):
    payload,uid,invoice,amount,url,created,status=row
    if status!='active':
        return status
    items=(await api(token,'getInvoices',invoice_ids=str(invoice)))['items']
    if len(items)!=1:
        raise ValueError('Invoice not found')
    item=items[0]
    if (item['invoice_id']!=invoice or item['payload']!=payload or item['asset']!='USDT'
            or Decimal(item['amount'])!=amount or item['status'] not in ('active','paid','expired')):
        raise ValueError('Invoice mismatch')
    with db:
        db.execute("UPDATE sandbox_invoices SET status=? WHERE payload=? AND status='active'",
                   (item['status'],payload))
    return db.execute('SELECT status FROM sandbox_invoices WHERE payload=?',(payload,)).fetchone()[0]


ERRORS=(aiohttp.ClientError,asyncio.TimeoutError,OSError,ValueError,TypeError,KeyError,AttributeError,InvalidOperation)


async def screen(store,uid,action):
    if uid not in store.owners:
        raise ValueError('Нет доступа.')
    db=store.db
    heading='Crypto Pay · TESTNET\nТолько тестовые USDT. Без ставок и вывода.\n'
    back=[('🎁 Тестовый баланс','sandbox')]+BACK
    path=store.testnet_file
    if not path or not path.is_file():
        return heading+'Добавь токен @CryptoTestnetBot в чате бота через /admin → Платежи → Testnet.',BACK
    try:
        token=path.read_text('ascii').strip()
        cmd,_,arg=action.partition(' ')
        if cmd=='sandbox':
            buttons=[(f'{n} USDT · {n*RATE} 🍌',f'testbuy {n}') for n in PACKS]
            for key,n in db.execute("""SELECT payload,amount FROM sandbox_invoices
                    WHERE uid=? AND status='active' ORDER BY rowid DESC LIMIT 4""",(uid,)):
                buttons.append((f'📋 Счёт {key[:5]} · {n} USDT','testcheck '+key))
            return heading+f'1 USDT = {RATE} 🍌\nТестовый баланс · {balance(db,uid)} 🍌',buttons+BACK
        if cmd=='testbuy' and arg in map(str,PACKS):
            key=secrets.token_hex(12)
            amount=int(arg)
            item=await api(token,'createInvoice',asset='USDT',amount=arg,payload=key,
                           description=f'TESTNET · {amount*RATE} тестовых бананов. Без вывода.',
                           expires_in=900,allow_comments=False)
            url=item['bot_invoice_url']
            if not valid_url(url) or item['status']!='active':
                raise ValueError('Unexpected test invoice')
            with db:
                db.execute('INSERT INTO sandbox_invoices VALUES(?,?,?,?,?,?,?)',
                           (key,uid,item['invoice_id'],amount,url,int(time.time()),'active'))
            status='active'
        elif cmd=='testcheck':
            row=db.execute('SELECT * FROM sandbox_invoices WHERE uid=? AND payload=?',(uid,arg)).fetchone()
            if not row:
                return heading+'Счёт не найден.',back
            key,_,_,amount,url,_,_=row
            status=await check(db,token,row)
        else:
            return heading+'Выбери сумму заново.',back
    except ERRORS:
        return heading+'Не удалось проверить данные Testnet. Проверь токен или повтори позже.',back
    if status=='paid':
        return heading+f'Оплачено · {amount*RATE} 🍌\nТестовый баланс · {balance(db,uid)} 🍌',back
    if status=='expired':
        return heading+'Срок счёта истёк.',back
    return (heading+f'Счёт {key[:5]} · {amount} USDT → {amount*RATE} 🍌\nОжидает оплаты.',
            [('💳 Оплатить в Testnet',url),('📋 Проверить','testcheck '+key)]+back)


async def poll(store):
    while True:
        await asyncio.sleep(10)
        path=store.testnet_file
        if not path or not path.is_file():
            continue
        rows=store.db.execute("""SELECT * FROM sandbox_invoices WHERE status='active'
            AND created>? ORDER BY created""",(int(time.time())-1200,)).fetchall()
        for row in rows:
            if row[1] in store.owners:
                try:
                    await check(store.db,path.read_text('ascii').strip(),row)
                except ERRORS:
                    continue
                await asyncio.sleep(.3)
