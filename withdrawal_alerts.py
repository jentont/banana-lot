"""Persistent Telegram delivery for withdrawal tickets, shared by bot and Mini App."""
import asyncio
import logging
import re
import sqlite3
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, RetryAfter, TelegramError

import tickets

log = logging.getLogger(__name__)


async def decide(query, actor, store):
    # Notification buttons survive restarts and do not depend on /admin sessions.
    match = re.fullmatch(r'wd:(approved|rejected):([1-9][0-9]{0,17})', query.data or '')
    if actor not in store.owners or not match:
        await query.answer('Действие недоступно.', show_alert=True)
        return
    status, tid = match.groups()
    try:
        tickets.resolve(store, actor, int(tid), status, '', True)
    except ValueError as exc:
        await query.answer(str(exc), show_alert=True)
        return
    await query.answer('Заявка №' + tid + ' · ' + tickets.STATUS[status])


async def send_one(bot, store, row):
    key, tid, chat, kind, event, attempts, uid, amount, current, mid, actor = row
    if kind == 'owner':
        if chat not in store.owners or current != event:
            return
        text = f'🍌 Вывод №{tid} · {amount} 🍌\nИгрок · ID {uid}'
        if event == 'open':
            async def notify(ids):
                markup = InlineKeyboardMarkup([[
                    InlineKeyboardButton('Одобрить', callback_data=f'wd:approved:{tid}', style='success',icon_custom_emoji_id=ids.get('💰')),
                    InlineKeyboardButton('Отклонить', callback_data=f'wd:rejected:{tid}', style='danger',icon_custom_emoji_id=ids.get('😢')),
                ]])
                return await bot.send_message(chat, text + '\nСумма в резерве.', reply_markup=markup)
            ids=getattr(store,'emoji_ids',{})
            try:msg=await notify(ids)
            except BadRequest:
                if not ids:raise
                msg=await notify({})
            return msg.message_id
        if mid:
            text += '\n' + tickets.STATUS[event]
            if event == 'approved':
                text += (f'\nПосле ручной выдачи открой /admin → Выводы → №{tid} → Выдано вручную.'
                         if chat == actor else f'\nВыдачу проводит владелец {actor}.')
            await bot.edit_message_text(text=text, chat_id=chat, message_id=mid, reply_markup=None)
        return
    details = {
        'approved': 'Одобрено. Ожидай ручной выдачи. Мы сообщим, когда она завершится.',
        'rejected': f'Заявка отклонена. {amount} 🍌 возвращены на баланс.',
        'paid': 'Владелец подтвердил ручную выдачу. Если есть вопросы, напиши в /tickets.',
    }
    await bot.send_message(chat, f'Вывод №{tid} · {amount} 🍌\n{details[event]}')


async def drain_one(bot, store):
    db = store.db
    row = db.execute("""
        SELECT n.id,n.ticket,n.chat,n.kind,n.event,n.attempts,t.uid,t.amount,t.status,o.mid,a.actor
        FROM withdrawal_alerts n JOIN tickets t ON n.ticket=t.id
        LEFT JOIN withdrawal_alerts o ON o.ticket=n.ticket AND o.chat=n.chat
            AND o.kind='owner' AND o.event='open'
        LEFT JOIN approvals a ON a.ticket=n.ticket
        WHERE n.due BETWEEN 0 AND ? AND NOT EXISTS (
            SELECT 1 FROM withdrawal_alerts p WHERE p.ticket=n.ticket AND p.chat=n.chat
            AND p.kind=n.kind AND p.id<n.id AND p.due>=0)
        ORDER BY n.id LIMIT 1
    """, (int(time.time()),)).fetchone()
    if not row:
        return False
    due, mid = -1, None
    try:
        mid = await send_one(bot, store, row)
    except (Forbidden, BadRequest) as exc:
        log.warning('Withdrawal alert %s unavailable: %s', row[0], type(exc).__name__)
        due = -2
    except RetryAfter as exc:
        seconds = exc.retry_after
        due = int(time.time()) + int(seconds.total_seconds() if hasattr(seconds,'total_seconds') else seconds) + 1
    except TelegramError:
        due = int(time.time()) + min(300, 2 ** min(row[5]+1, 9))
    with db:
        db.execute('UPDATE withdrawal_alerts SET due=?,mid=?,attempts=attempts+1 WHERE id=?',
                   (due, mid, row[0]))
    return True


async def deliver(bot, store):
    while True:
        try:
            store.alert_ready.clear()
            if await drain_one(bot, store):
                continue
            await asyncio.wait_for(store.alert_ready.wait(), timeout=2)
        except asyncio.TimeoutError:
            pass
        except sqlite3.Error:
            log.exception('Withdrawal alert storage unavailable')
            await asyncio.sleep(2)
