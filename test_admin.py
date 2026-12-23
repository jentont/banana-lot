import unittest
import admin_ops
from types import SimpleNamespace
admin=SimpleNamespace()
admin.change=lambda a:admin_ops.change(admin.store,a,1,True)
admin.segment=lambda k:admin_ops.segment(admin.db,k)
from store import Store
from games import ODDS

class PanelTest(unittest.TestCase):
    def setUp(self):
        admin.store=Store(':memory:')
        admin.db=admin.store.db
        admin.DEMO=True
        self.event=0
        self.action('daily')
    def action(self,text):
        self.event+=1
        return admin.store.handle(1,text,self.event,'demobot')
    def config(self,game,enabled,values=None):
        admin.change(dict(cmd='game',game=game,enabled=enabled,values=values,revision=admin.store.config()['revision']))
    def test_suspend(self):
        self.action('play mines 10 1')
        r=admin.store.load(1)['round']
        self.config('mines',False)
        self.assertIn('💥',self.action('move '+str(r['bombs'][0]))[0])
        self.assertNotIn('mines',str(self.action('games')))
        self.assertIn('недоступна',self.action('play mines 10 1')[0])
    def test_chances(self):
        self.action('chest 10')
        with self.assertRaises(ValueError):self.config('chest',True,[5]*5)
        self.config('chest',True,[0,0,100,0,0])
        self.assertIn('изменились',self.action('play chest 10 1')[0])
        self.assertEqual(admin.store.load(1)['balance'],10)
        self.assertIn('100%',self.action('chest 10')[0])
        self.action('play chest 10 1')
        self.assertEqual(admin.store.load(1)['balance'],20)
        self.assertEqual(ODDS['chest'][0],50)
    def test_mailing(self):
        self.action('stop')
        self.assertEqual(list(admin.segment('all')),[])
        self.action('subscribe')
        admin.change(dict(cmd='mail',body='Привет',segment='all',count=1))
        self.assertEqual(admin.db.execute('select state from campaigns').fetchone()[0],'demo')
    def test_wallet(self):
        admin.change(dict(cmd='balance',id=1,delta=-2,reason='test'))
        self.assertEqual(admin.store.load(1)['balance'],8)
        admin.change(dict(cmd='block',id=1,value=True))
        self.assertIn('приостановлен',self.action('games')[0])
        self.assertEqual(list(admin.segment('all')),[])
    def test_terms(self):
        self.assertIn('условия принимаю',str(self.action('buy 10')))
        self.assertEqual(admin.db.execute('select count(*) from orders').fetchone()[0],0)
        self.assertEqual(self.action('accept 10')[2],'invoice')
        self.assertEqual(admin.store.load(1)['policy'],2)
from telegram_admin import Panel
class ChatTest(unittest.TestCase):
    def setUp(self):
        self.db=Store(':memory:')
        for u in (1,2,3):
            self.db.handle(u,'start',u,'demo')
        self.p=Panel(None,self.db,1,True)
    def step(self,text,u=1):
        self.r=self.p.process(u,text)
        return self.r
    def click(self,label,u=1):
        return self.step(next(key for name,key in self.r[1] if label in name),u)
    def test_support_contact(self):
        self.step('/admin')
        self.click('Поддержка')
        self.step('https://example.com')
        self.assertEqual(self.p.sessions[1]['input'],'contact')
        self.step('New_Support')
        self.assertEqual(self.db.support,'@rifonv')
        self.click('Подтвердить')
        for event,cmd in enumerate(('terms','help','paysupport','balance','shop','tickets','support','buy 10'),100):
            text=self.db.handle(3,cmd,event,'demo')[0]
            self.assertIn('@New_Support',text)
            self.assertNotIn('@rifonv',text)
        with self.db.db:
            self.db.db.execute("REPLACE INTO settings VALUES('second_admin','2')")
        self.assertNotIn('Поддержка',str(self.step('/admin',2)[1]))
        self.assertNotIn('input',self.p.sessions[2])
        self.step('adm:nav:contact',2)
        self.assertNotIn('input',self.p.sessions[2])

    def test_roles(self):
        self.assertFalse(self.step('/admin',3)[1])
        self.step('/admin')
        self.click('Администраторы')
        self.click('Добавить')
        self.step('2')
        self.click('Подтвердить')
        self.assertTrue(Panel(None,self.db,1).allowed(2))
        self.step('/admin',2)
        self.assertNotIn('Администраторы',str(self.r))
        self.click('Инструменты',2)
        self.assertNotIn('Скачать',str(self.r))
        old=self.r[1][0][1]
        self.step('/admin')
        self.click('Администраторы')
        self.click('Удалить')
        self.click('Подтвердить')
        self.assertFalse(self.step(old,2)[1])
    def test_files(self):
        for label in ('Скачать','CSV'):
            self.step('/admin')
            self.click('Инструменты')
            self.click(label)
            raw=self.click('Подтвердить')[2][1]
            self.assertTrue(raw.startswith(b'SQLite' if label=='Скачать' else b'\xef\xbb\xbf'))
    def test_buttons(self):
        self.step('/admin')
        self.click('Игры')
        self.click('Лаки')
        self.click('шансы')
        self.step('50 30 15 5')
        submit=self.r[1][0][1]
        self.click('Подтвердить')
        self.assertEqual(self.db.config()['odds']['lucky'],[50,30,15,5])
        self.assertIn('устарела',self.step(submit)[0])
    def test_text_mailing(self):
        self.step('/admin')
        self.click('Рассылки')
        self.click('Все подписанные')
        self.step('Демо')
        self.click('Подтвердить')
        self.assertIn('никто',self.r[0])
    def test_owner_required(self):
        self.assertFalse(Panel(None,self.db,0).allowed(1))
