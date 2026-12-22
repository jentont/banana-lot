import unittest
import time
from unittest.mock import AsyncMock
from types import SimpleNamespace
from bot import *
from games import *

class Test(unittest.TestCase):
    def test_game_buttons_use_yellow_pack(self):
        ids = {icon: str(i+1) for i, icon in enumerate(ICONS)}
        for game, label in names.items():
            _, markup = layout('', [(label, game)], 'n', ids, '')
            button = markup.inline_keyboard[0][0]
            self.assertTrue(button.icon_custom_emoji_id, game)
            self.assertEqual(button.text, label.split(' ', 1)[1])
            self.assertEqual(button.callback_data, 'n:' + game)

    def setUp(self):
        self.db=Store(':memory:')
        self.n=0
    def call(self,action,u=1,key=None):
        self.n+=1
        return self.db.handle(u,action,self.n,'samplebot',key)
    def test_payment(self):
        self.call('start')
        self.call('start ref_1',2)
        self.assertIsNone(self.call('buy 50',2)[2])
        key,n,*_=self.call('accept 50',2)
        d=self.db
        for uid,amt,cur in [(1,n,'XTR'),(2,n+1,'XTR'),(2,n,'USD')]:
            self.assertFalse(d.check(uid,key,amt,cur))
        self.assertTrue(d.check(2,key,n,'XTR'))
        self.assertFalse(d.check(2,key,n,'XTR'))
        for charge in ['a','a','b']:
            d.credit(2,key,n,'XTR',charge)
        self.assertEqual(d.load(2)['balance'],50)
        self.assertEqual(d.load(1)['balance'],5)
    def test_games(self):
        for game in names:
            for label,c in choices(game):
                for _ in range(30):
                    s={'balance':10}
                    result=deal(s,game,10,c)
                    self.assertEqual(s['balance'],0)
                    if not result:
                        r=s['round']
                        if game=='mines':
                            advance(r,next(str(i) for i in range(25) if i not in r['bombs']))
                            result=advance(r,'take')
                            self.assertIn(result[1],(9,10,11))
                        elif game=='tower':
                            result=advance(r,'0') or advance(r,'take')
                        else:
                            result=advance(r,'hit') or advance(r,'stand')
                    self.assertGreaterEqual(result[1],0)
        self.assertEqual(score(['A♠','A♥','9♦']),21)
    def test_round(self):
        self.call('daily')
        self.call('daily')
        self.assertEqual(self.db.load(1)['balance'],10)
        t,b,a,k=self.call('mines 10')
        self.call('play mines 10 5',1,k)
        self.call('play mines 10 5',1,k)
        self.assertEqual(self.db.load(1)['balance'],0)
        r=self.db.load(1)['round']
        self.call('move '+str(r['bombs'][0]))
        self.assertIsNone(self.db.load(1)['round'])
        self.call('spin')
        v=self.db.load(1)['balance']
        self.call('spin')
        self.assertEqual(self.db.load(1)['balance'],v)
    def test_menu(self):
        from store import MENU
        for _,cmd in MENU:
            t,b,a,n=self.call(cmd)
            caption,kb=layout(t,b,n,{i:str(j+100) for j,i in enumerate(ICONS)},'https://t.me/addemoji/foo')
            self.assertTrue(caption)
            self.assertTrue(kb)
            self.assertTrue(all(len((x.callback_data or '').encode())<=64 for row in kb.inline_keyboard for x in row))
    def test_tournament(self):
        self.call('start')
        self.db.db.execute("INSERT INTO tournament VALUES('2020-01-05',1,5,0)")
        self.call('start')
        self.call('start')
        self.assertEqual(self.db.load(1)['balance'],1000)
    def test_pack(self):
        fake=SimpleNamespace(username='testbot',create_new_sticker_set=AsyncMock(),
           get_sticker_set=AsyncMock(side_effect=[BadRequest('STICKERSET_INVALID'),SimpleNamespace(stickers=[])]))
        asyncio.run(pack(fake,1))
        items=fake.create_new_sticker_set.call_args.args[3]
        self.assertEqual(len(items),16)
        for sticker in items:
            self.assertEqual(sticker.format,'video')
            self.assertEqual(len(sticker.emoji_list),1)
            self.assertTrue(sticker.sticker.attach_uri)
    def test_section_banners(self):
        bot=SimpleNamespace(username='bot',send_photo=AsyncMock(return_value=None))
        hub=Hub(bot,self.db,{},'')
        for action in ('start','menu','games','profile','balance','shop','bonus','withdraw'):
            result=self.call('start' if action=='menu' else action)
            asyncio.run(hub.send(1,result,action=action))
            expected=ROOT/'assets'/'sections'/f'{action}.jpg'
            self.assertTrue(bot.send_photo.call_args.kwargs['photo']==expected.read_bytes(),action)

    def test_expired_disabled_and_duplicate_promos(self):
        db=self.db.db
        db.execute("INSERT INTO promos VALUES('GIFT',20,10,?,1)",(int(time.time())+1000,))
        self.call('promo gift')
        self.call('promo GIFT')
        self.assertEqual(self.db.load(1)['balance'],20)
        db.execute("UPDATE promos SET enabled=0")
        self.call('promo GIFT',2)
        db.execute("UPDATE promos SET enabled=1,expires=1")
        self.call('promo GIFT',2)
        self.assertEqual(self.db.load(2)['balance'],0)
        self.assertEqual(db.execute('SELECT count(*) FROM redemptions').fetchone()[0],1)

    def test_disabled_spin_keeps_daily_credit(self):
        self.db.db.execute("""INSERT INTO settings VALUES('games','{"disabled":["slots"],"revision":1,"odds":{}}')""")
        self.assertNotIn('free slots',dict(self.call('spin')[1]).values())
        with self.assertRaises(ValueError):self.call('free slots')
        self.assertNotIn('free_spin',self.db.load(1))
        self.call('free lucky')
        self.assertIn('free_spin',self.db.load(1))

    def test_hub(self):
        bot=SimpleNamespace(username='bot',send_message=AsyncMock(),send_photo=AsyncMock(),send_invoice=AsyncMock())
        h=Hub(bot,self.db,{},'')
        for cmd in ['start','shop','buy 10','accept 10']:
            asyncio.run(h.send(1,self.call(cmd)))
        self.assertEqual(bot.send_invoice.call_args.kwargs['currency'],'XTR')
        self.assertEqual(bot.send_invoice.call_args.kwargs['prices'][0].amount,10)
if __name__=='__main__':
    unittest.main()
