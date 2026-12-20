import itertools
import unittest
from collections import Counter
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from telegram.error import BadRequest
from bot import Hub, media
from games import SYMBOLS, deal, names
from store import Store


class SlotsTest(unittest.TestCase):
    def test_combinations(self):
        prizes = Counter()
        for reels in itertools.product(SYMBOLS, repeat=3):
            state = {'balance': 100}
            with patch('games.rng.choice', side_effect=reels):
                label, prize = deal(state, 'slots', 100, 'go')
            prizes[prize] += 1
            self.assertEqual('ДЖЕКПОТ' in label, reels == ('7️⃣',)*3)
            self.assertEqual(state['round']['reveal'], list(reels))
        self.assertEqual(prizes, {0:120, 150:90, 400:5, 5000:1})
        self.assertTrue(set(names) <= media.keys())

    def test_jackpot(self):
        store = Store(':memory:')
        self.addCleanup(store.db.close)
        store.handle(1,'daily',1,'bot')
        key = store.handle(1,'slots 10',2,'bot')[3]
        with patch('games.rng.choice',return_value='7️⃣'):
            store.handle(1,'play slots 10 go',3,'bot',key)
            store.handle(1,'play slots 10 go',4,'bot',key)
        self.assertEqual(store.load(1)['balance'],500)
        history = store.handle(1,'jackpot',5,'bot')[0]
        self.assertEqual(history.count('Ты · 500'),1)


class InlineTests(unittest.IsolatedAsyncioTestCase):
    async def test_uneditable(self):
        store = Store(':memory:')
        self.addCleanup(store.db.close)
        bot = NS(username='test',send_photo=AsyncMock(),send_message=AsyncMock())
        hub = Hub(bot,store,{},'')
        store.handle(1,'daily',1,'bot')
        key = store.handle(1,'slots 10',2,'bot')[3]
        query = NS(data=key+':play slots 10 go',answer=AsyncMock(),
                   edit_message_media=AsyncMock(side_effect=BadRequest('message to edit not found')))
        update = NS(effective_message=NS(chat=NS(type='private',id=1),successful_payment=None),
                    callback_query=query,effective_user=NS(id=1),update_id=3,pre_checkout_query=None)
        await hub.update(update)
        bot.send_photo.assert_awaited_once()
        self.assertEqual(store.db.execute('SELECT count(*) FROM rounds').fetchone()[0],1)
        query.edit_message_media.side_effect=BadRequest('Message is not modified')
        await hub.send(1,store.handle(1,'profile',4,'bot'),query=query,action='profile')
        bot.send_photo.assert_awaited_once()
        bot.send_message.assert_not_awaited()
