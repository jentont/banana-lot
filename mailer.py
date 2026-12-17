import asyncio
from telegram.error import RetryAfter, TelegramError

async def deliver(bot,store):
    db=store.db
    while True:
        await asyncio.sleep(.15)
        with db:
            db.execute("UPDATE campaigns SET state='done' WHERE state='sending' AND NOT EXISTS(SELECT 1 FROM deliveries WHERE cid=campaigns.id AND status IN ('pending','working'))")
            row=db.execute("""SELECT cid,uid,body FROM deliveries JOIN campaigns ON campaigns.id=cid
                WHERE status='pending' AND state='sending' ORDER BY cid LIMIT 1""").fetchone()
            if row:
                cid,uid,body=row
                user=store.load(uid)
                status='skipped' if user.get('optout') or user.get('blocked') else 'working'
                db.execute('UPDATE deliveries SET status=? WHERE cid=? AND uid=?',(status,cid,uid))
        if not row:
            await asyncio.sleep(1)
            continue
        if status!='working':
            continue
        try:
            await bot.send_message(uid,body+'\n\n/stop — отключить рассылки')
            status='sent'
        except RetryAfter as exc:
            await asyncio.sleep(int(exc.retry_after)+1)
            status='pending'
        except TelegramError:
            status='error'
        with db:
            db.execute('UPDATE deliveries SET status=? WHERE cid=? AND uid=?',(status,cid,uid))
