import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace as NS

from telegram import ReplyKeyboardMarkup
from telegram.error import BadRequest
from bot import Hub
from quick import ACTIONS, keyboard
from storage import database_path, backup
from store import Store
from telegram_admin import Panel


class StorageTest(unittest.TestCase):
    def test_redeploy(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            volume=path/'data'
            with patch.dict(os.environ,DATA_DIR=str(volume)):
                p=database_path(path/'release1')
                first=Store(p)
                first.handle(101,'daily',1,'test')
                first.handle(101,'play mines 10 3',2,'test')
                first.db.execute("insert into settings values('second_admin','123')")
                first.db.commit()
                first.db.close()
                second=Store(database_path(path/'release2'))
                self.assertEqual(second.load(101)['balance'],0)
                self.assertEqual(len(second.load(101)['round']['bombs']),3)
                self.assertEqual(second.db.execute("select v from settings where k='second_admin'").fetchone()[0],'123')
                second.db.close()
                snap=next((volume/'backups').glob('*.sqlite3'))
                c=sqlite3.connect(snap)
                self.assertEqual(c.execute('pragma integrity_check').fetchone()[0],'ok')
                self.assertEqual(c.execute('select count(*) from users').fetchone()[0],1)
                c.close()
                p.rename(volume/'moved.sqlite3')
                with self.assertRaises(RuntimeError):database_path(path/'release3')

    def test_legacy_and_rotation(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            old=Store(root/'banana.sqlite3')
            old.handle(9,'daily',1,'bot')
            old.db.close()
            with patch.dict(os.environ,DATA_DIR=str(root/'data')):
                p=database_path(root)
                s=Store(p)
                self.assertEqual(s.load(9)['balance'],10)
                s.db.close()
                for n in range(1,9):
                    (p.parent/'backups'/f'banana-2020-01-0{n}.sqlite3').touch()
                backup(p)
                self.assertEqual(len(list((p.parent/'backups').glob('*.sqlite3'))),7)


class KeyboardTest(unittest.IsolatedAsyncioTestCase):
    async def test_buttons(self):
        kb=keyboard({'🎰':'999'})
        self.assertTrue(kb.is_persistent)
        self.assertEqual(kb.keyboard[0][0].icon_custom_emoji_id,'999')
        self.assertEqual(kb.keyboard[0][0].style,'primary')
        self.assertEqual(kb.keyboard[0][1].style,'success')
        self.assertEqual(len(kb.keyboard),3)
        self.assertEqual(len(keyboard({},True).keyboard),4)
        for row in kb.keyboard:
            for button in row:self.assertIn(button.text,ACTIONS)

    async def test_navigation(self):
        bot=NS(username='bot',send_photo=AsyncMock(side_effect=[BadRequest('icons')]+[NS(photo=[NS(file_id='xyz')])]*9),send_message=AsyncMock())
        store=Store(':memory:')
        hub=Hub(bot,store,{'🎰':'99'},'')
        hub.panel=Panel(bot,store,5)
        for event,text in enumerate(['/start','💰 Баланс','Игры','Бонусы','Профиль','⭐ Пополнить','Управление']):
            m=NS(chat=NS(type='private',id=5),text=text,successful_payment=None)
            await hub.update(NS(pre_checkout_query=None,callback_query=None,effective_user=NS(id=5),effective_message=m,update_id=event))
        kb=bot.send_photo.call_args_list[1].kwargs['reply_markup']
        self.assertIsInstance(kb,ReplyKeyboardMarkup)
        self.assertEqual(kb.keyboard[0][0].text,'🎰 Игры')
        self.assertIsNotNone(hub.panel.sessions[5])
        self.assertEqual(store.load(5)['balance'],0)
        self.assertEqual(store.db.execute('select count(*) from orders').fetchone()[0],0)

class OwnerTests(unittest.TestCase):
    def test_owner_ids(self):
        from bot import parse_owner_ids
        self.assertEqual(parse_owner_ids(''),())
        self.assertEqual(parse_owner_ids('123'),(123,))
        self.assertEqual(parse_owner_ids(' 321, 123,321, '),(321,123))
        for bad in ['123,@someone','123 456','0','-1',',,']:
            with self.assertRaises(ValueError):
                parse_owner_ids(bad)

    def test_coowners(self):
        db=Store(':memory:')
        Panel(None,db,1)
        with db.db:
            db.db.execute("INSERT INTO settings VALUES('second_admin','3')")
        panel=Panel(None,db,(2,1))
        for uid in (1,2):
            self.assertIn('Администраторы',str(panel.process(uid,'/admin')))
            key=next(k for label,k in panel.process(uid,'/admin')[1] if 'Инструменты' in label)
            self.assertIn('Скачать БД',str(panel.process(uid,key)))
        self.assertTrue(panel.allowed(3))
        self.assertNotIn('Администраторы',str(panel.process(3,'/admin')))
        self.assertFalse(panel.allowed(4))
        self.assertTrue(Panel(None,db,(1,2)).allowed(3))
        self.assertEqual(Panel(None,db,(1,2,3)).second(),0)
        self.assertFalse(Panel(None,db,(1,2)).allowed(3))

class WithdrawalChatTest(unittest.IsolatedAsyncioTestCase):
    async def test_private_chat_reserve_and_reject(self):
        bot=NS(username='bot',send_message=AsyncMock(),send_photo=AsyncMock(return_value=NS(photo=[])))
        store=Store(':memory:')
        self.addCleanup(store.db.close)
        user=store.load(7)
        user['balance']=500
        with store.db:store.save(7,user)
        hub=Hub(bot,store,{},'')
        hub.panel=Panel(bot,store,5)
        for event,text in enumerate(['/withdraw','500',None]):
            m=NS(chat=NS(type='private',id=7),text=text,successful_payment=None)
            callback=None
            if text is None:
                button=bot.send_photo.call_args.kwargs['reply_markup'].inline_keyboard[0][0]
                self.assertEqual(button.text,'Подтвердить')
                callback=NS(data=button.callback_data,answer=AsyncMock(),edit_message_media=AsyncMock(return_value=NS(photo=[])))
            await hub.update(NS(pre_checkout_query=None,callback_query=callback,effective_user=NS(id=7),effective_message=m,update_id=event))
        self.assertEqual(store.load(7)['balance'],0)
        result=hub.panel.process(5,'/admin')
        for label in ('Выводы','№1','Отклонить','Подтвердить'):
            result=hub.panel.process(5,next(value for title,value in result[1] if label in title))
        self.assertEqual(store.load(7)['balance'],500)

class PreviousButtonsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot=NS(username='bot',send_message=AsyncMock(),send_photo=AsyncMock(
            return_value=NS(photo=[NS(file_id='start')])),send_invoice=AsyncMock())
        self.store=Store(':memory:')
        self.addCleanup(self.store.db.close)
        self.hub=Hub(self.bot,self.store,{},'')
        self.hub.panel=Panel(self.bot,self.store,5)
        self.event=50

    async def press(self,data):
        self.event+=1
        self.edit=AsyncMock(return_value=NS(photo=[]))
        query=NS(data=data,answer=AsyncMock(),edit_message_media=self.edit)
        message=NS(chat=NS(type='private',id=5),text=None,successful_payment=None)
        await self.hub.update(NS(pre_checkout_query=None,callback_query=query,
            effective_user=NS(id=5),effective_message=message,update_id=self.event))
        query.answer.assert_awaited_once()

    async def message(self,text):
        self.event+=1
        message=NS(chat=NS(type='private',id=5),text=text,successful_payment=None)
        await self.hub.update(NS(pre_checkout_query=None,callback_query=None,
            effective_user=NS(id=5),effective_message=message,update_id=self.event))
        return self.bot.send_photo.call_args.kwargs['reply_markup']

    async def test_admin_after_withdrawal(self):
        user=self.store.load(5)
        user['balance']=600
        with self.store.db:self.store.save(5,user)
        menu=await self.message('Управление')
        buttons=[b for row in menu.inline_keyboard for b in row]
        stats=next(b.callback_data for b in buttons if 'Статистика' in b.text)
        cash=next(b.callback_data for b in buttons if 'Выводы' in b.text)
        await self.message('🍌 Вывод')
        self.assertEqual(self.store.load(5)['form'],'withdraw')
        await self.press(stats)
        self.assertIn('Игроков всего',self.edit.call_args.kwargs['media'].caption)
        self.assertNotIn('form',self.store.load(5))
        await self.press(cash)
        self.assertIn('Очередь пуста',self.edit.call_args.kwargs['media'].caption)
        await self.message('Вывод')
        await self.message('👑 Управление')
        self.assertNotIn('form',self.store.load(5))
        self.hub.panel=Panel(self.bot,self.store,5)
        await self.press(stats)
        self.edit.assert_awaited_once()
        self.assertEqual(self.store.load(5)['balance'],600)

    async def test_admin_old_confirmation_only_reopens_menu(self):
        panel=self.hub.panel
        panel.process(5,'/admin')
        panel.process(5,'adm:nav:tools')
        backup=next(k for k,a in panel.sessions[5]['buttons'].items() if a=='backup')
        confirm=panel.process(5,backup)[1][0][1]
        await self.message('Баланс')
        await self.press(confirm)
        self.assertIn('Владелец',self.edit.call_args.kwargs['media'].caption)
        self.assertFalse(panel.process(6,'adm:nav:stats 7')[1])
        self.assertFalse(panel.process(5,'adm:nav:yes')[1])

    async def test_old_bonus_and_menu(self):
        key=self.store.handle(5,'bonus',1,'bot')[3]
        self.store.handle(5,'profile',2,'bot')
        await self.press(key+':daily')
        await self.press(key+':daily')
        self.assertEqual(self.store.load(5)['balance'],10)
        self.assertIn('До бонуса',self.edit.call_args.kwargs['media'].caption)
        await self.press(key+':start')
        self.edit.assert_awaited_once()
        self.bot.send_photo.assert_not_awaited()
        self.bot.send_message.assert_not_awaited()
        await self.press(key+':mines 10')
        self.assertIn('play mines 10',str(self.edit.call_args.kwargs['reply_markup']))

    async def test_stale_operations_silent(self):
        key=self.store.handle(5,'daily',1,'bot')[3]
        current=self.store.handle(5,'mines 10',2,'bot')[3]
        for action in ('play mines 10 1','move 0','buy 10','accept 10','reserve','submit 500'):
            await self.press(key+':'+action)
        await self.press('adm:expired:0')
        self.bot.send_message.assert_not_awaited()
        self.bot.send_invoice.assert_not_awaited()
        self.assertEqual(self.store.load(5)['nonce'],current)
        self.assertEqual(self.store.load(5)['balance'],10)
        await self.press(current+':play mines 10 1')
        self.assertEqual(self.store.load(5)['balance'],0)
        self.assertEqual(self.store.load(5)['round']['opened'],[])
