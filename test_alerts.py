import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from telegram.error import TimedOut, Forbidden

from bot import Hub
from store import Store
from tickets import resolve
from withdrawal_alerts import drain_one


class AlertTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Store(':memory:', (10, 20))
        self.addCleanup(self.store.db.close)
        self.bot = NS(send_message=AsyncMock(return_value=NS(message_id=33)),
                      edit_message_text=AsyncMock())
        self.hub = Hub(self.bot, self.store, {}, '')
        s = self.store.load(7)
        s['balance'] = 900
        with self.store.db:
            self.store.save(7, s)
        self.store.handle(7, 'withdraw', 1, 'test')
        self.store.handle(7, 'submit 500', 2, 'test')
        self.assertFalse(self.store.alert_ready.is_set())
        self.store.handle(7, 'reserve', 3, 'test')
        self.assertTrue(self.store.alert_ready.is_set())

    async def drain(self):
        for _ in range(10):
            if not await drain_one(self.bot, self.store):
                return
        self.fail('queue failed to drain')

    async def click(self, uid, data):
        query = NS(data=data, answer=AsyncMock())
        await self.hub.update(NS(pre_checkout_query=None, effective_user=NS(id=uid),
                                 effective_message=NS(chat=NS(type='private', id=uid)),
                                 callback_query=query))
        return query.answer.await_args

    async def test_approve_then_manual_payment(self):
        await self.drain()
        calls = self.bot.send_message.await_args_list
        self.assertEqual([c.args[0] for c in calls], [10,20])
        buttons = calls[0].kwargs['reply_markup'].inline_keyboard[0]
        self.assertEqual([b.text for b in buttons], ['Одобрить','Отклонить'])
        denied = await self.click(7, buttons[0].callback_data)
        self.assertTrue(denied.kwargs['show_alert'])
        await self.click(10, buttons[0].callback_data)
        stale = await self.click(20, buttons[1].callback_data)
        self.assertTrue(stale.kwargs['show_alert'])
        await self.drain()
        self.assertEqual(self.bot.edit_message_text.await_count, 2)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[-1].args[0], 7)
        self.assertIn('Одобрено', calls[-1].args[1])
        resolve(self.store,10,1,'paid','',True,'approved')
        await self.drain()
        self.assertIn('подтвердил ручную выдачу', calls[-1].args[1])
        self.assertEqual(self.store.load(7)['balance'],400)

    async def test_reject_once(self):
        await self.drain()
        await self.click(20,'wd:rejected:1')
        await self.click(20,'wd:rejected:1')
        await self.drain()
        self.assertEqual(self.store.load(7)['balance'],900)
        self.assertEqual(self.bot.send_message.await_count,3)
        self.assertIn('500 🍌 возвращены',self.bot.send_message.await_args.args[1])

    async def test_retry_and_admin_decision(self):
        self.bot.send_message.side_effect=[TimedOut(),Forbidden('blocked')]
        await self.drain()
        self.bot.send_message.side_effect=None
        self.store.db.execute('UPDATE withdrawal_alerts SET due=0 WHERE due>0')
        self.store.db.commit()
        await self.drain()
        self.assertEqual(self.bot.send_message.await_args.args[0],10)
        resolve(self.store,10,1,'rejected','',True)
        await self.drain()
        self.assertEqual(self.bot.send_message.await_args.args[0],7)
        self.assertEqual(self.bot.edit_message_text.await_count,1)
