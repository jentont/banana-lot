import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from telegram.error import BadRequest
from telegram_admin import Panel
from store import Store


class CryptoSettingsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'test.key'
        self.store = Store(':memory:')
        self.addCleanup(self.store.db.close)
        self.bot = SimpleNamespace(token='1:'+'b'*32, send_photo=AsyncMock(return_value=None))
        self.panel = Panel(self.bot, self.store, [1], crypto_file=self.path)
        self.store.db.execute("REPLACE INTO settings VALUES('second_admin','2')")
        self.token = '99:'+'a'*32

    def go(self, *actions, uid=1):
        result = self.panel.process(uid, '/admin')
        for action in actions:
            buttons = self.panel.sessions[uid]['buttons']
            result = self.panel.process(uid, next(k for k,v in buttons.items() if v==action))
        return result

    async def submit(self, fail=False):
        self.go('pay','crypto','crypto edit')
        user = SimpleNamespace(id=1, type='private')
        msg = SimpleNamespace(chat=user, text=self.token,
                              delete=AsyncMock(side_effect=BadRequest('failed') if fail else None))
        await self.panel.receive(SimpleNamespace(effective_user=user,effective_message=msg,callback_query=None))
        msg.delete.assert_awaited_once()
        self.assertNotIn(self.token, self.bot.send_photo.call_args.kwargs['caption'])
        self.assertNotIn(self.token, repr(self.panel.sessions))
        self.assertNotIn(self.token, ''.join(self.store.db.iterdump()))

    async def test_owner_only_and_removal(self):
        self.go('pay',uid=2)
        self.assertNotIn('crypto', self.panel.sessions[2]['buttons'].values())
        with patch('crypto_settings.verify',return_value=True):
            await self.submit()
        self.assertEqual(self.path.read_text(), self.token)
        self.go('pay','crypto','crypto remove','crypto delete')
        self.assertFalse(self.path.exists())

    async def test_separate_testnet_key(self):
        self.store.testnet_file=self.path.with_name('sandbox.key')
        self.path.write_text('untouched')
        self.go('pay','testnet','testnet edit')
        user=SimpleNamespace(id=1,type='private')
        msg=SimpleNamespace(chat=user,text=self.token,delete=AsyncMock())
        with patch('testnet_pay.api',return_value={'app_id':1}) as api:
            await self.panel.receive(SimpleNamespace(effective_user=user,effective_message=msg,callback_query=None))
            api.assert_awaited_once_with(self.token,'getMe')
        msg.delete.assert_awaited_once()
        self.assertEqual(self.store.testnet_file.read_text(),self.token)
        self.assertEqual(self.path.read_text(),'untouched')
        self.assertNotIn(self.token,''.join(self.store.db.iterdump()))
        self.go('pay',uid=2)
        self.assertNotIn('testnet',self.panel.sessions[2]['buttons'].values())

    async def test_preserve_old(self):
        self.path.write_text('old')
        with patch('crypto_settings.verify',return_value=False) as verify:
            await self.submit(True)
            verify.assert_not_awaited()
            await self.submit()
            verify.assert_awaited_once()
        self.assertEqual(self.path.read_text(),'old')
