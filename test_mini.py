import hashlib,hmac,json,time,unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode
from aiohttp.test_utils import TestClient,TestServer
from mini import application,Store

URL='https://example.test'
def signed(uid,age=0):
    d=dict(auth_date=str(int(time.time())-age),user=json.dumps({'id':uid}))
    key=hmac.digest(b'WebAppData',b'test','sha256')
    d['hash']=hmac.new(key,('\n'.join(k+'='+v for k,v in sorted(d.items()))).encode(),hashlib.sha256).hexdigest()
    return urlencode(d)

class AppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot=SimpleNamespace(token='test',username='TestBot',create_invoice_link=AsyncMock(return_value='https://example.test/invoice'))
        self.store=Store(':memory:')
        self.client=TestClient(TestServer(application(self.store,self.bot,(1,),URL)))
        await self.client.start_server()
    async def asyncTearDown(self):
        await self.client.close()
        self.store.db.close()
    async def send(self,action,uid=1,status=200,**opts):
        body=dict(auth=signed(uid),action=action)
        body.update(opts)
        r=await self.client.post('/api',json=body,headers={'Origin':URL})
        self.assertEqual(r.status,status)
        if r.status==200:return await r.json()
    async def test_roles(self):
        await self.send('start',auth='',status=401)
        await self.send('start',auth=signed(1,3700),status=401)
        await self.send('/admin',2,admin=True,status=403)
        data=await self.send('/admin',admin=True)
        self.assertEqual(data['section'],'home')
        stats=await self.send(data['buttons'][0][1],admin=True)
        self.assertEqual(stats['section'],'stats')
    async def test_promo_admin_and_redemption(self):
        panel=await self.send('/admin',admin=True)
        for label in ('Промокоды','Создать промокод','BANANA 30 1 7','Создать'):
            action=label if panel['field'] else next(a for k,a in panel['buttons'] if label in k)
            panel=await self.send(action,admin=True)
        self.assertIn('0/1',panel['text'])
        menu=await self.send('bonus',2)
        form=await self.send('promo',2,nonce=menu['nonce'])
        self.assertEqual(form['field'],'promo')
        result=await self.send('submit banana',2,nonce=form['nonce'])
        self.assertEqual(result['balance'],30)
        await self.send('submit banana',2,nonce=form['nonce'],status=409)
        self.store.handle(3,'promo BANANA',1,'test')
        self.assertEqual(self.store.load(3)['balance'],0)

    async def test_shared_free_spin(self):
        from unittest.mock import patch
        menu=await self.send('bonus')
        pick=await self.send('spin',nonce=menu['nonce'])
        with patch('games.rng.choice',return_value='7️⃣'):
            result=await self.send('free slots',nonce=pick['nonce'])
        self.assertEqual(result['balance'],1500)
        self.assertEqual(result['reveal']['cost'],0)
        await self.send('free lucky',nonce=pick['nonce'],status=409)
        self.assertIn('До спина',self.store.handle(1,'free lucky',1,'test')[0])
        menu=await self.send('bonus')
        self.assertEqual((await self.send('daily',nonce=menu['nonce']))['balance'],1510)
        with patch('store.time.time',return_value=self.store.load(1)['free_spin']+86400),patch('games.rng.choices',return_value=[1]):
            self.store.handle(1,'free lucky',2,'test')
        self.assertEqual(self.store.load(1)['balance'],1555)

    async def test_store(self):
        menu=await self.send('bonus')
        await self.send('daily',nonce=menu['nonce'])
        start=await self.send('plinko 10')
        old=start['nonce']
        await self.send('play plinko 10 go',nonce=old)
        await self.send('play plinko 10 go',nonce=old,status=409)
        self.assertEqual(self.store.db.execute('select count(*) from rounds').fetchone()[0],1)
        self.assertEqual((await self.send('start'))['balance'],self.store.load(1)['balance'])
    async def test_testnet_isolation(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from bot import layout
        import testnet_pay
        self.store.owners=frozenset([1])
        self.assertNotIn('sandbox',str((await self.send('shop',2))['buttons']))
        await self.send('sandbox',2,status=409)
        shop=await self.send('shop')
        self.assertIn('sandbox',str(shop['buttons']))
        with TemporaryDirectory() as folder,patch('testnet_pay.api') as api:
            self.store.testnet_file=Path(folder)/'test.key'
            self.store.testnet_file.write_text('dummy')
            menu=await self.send('sandbox',nonce=shop['nonce'])
            url='https://t.me/CryptoTestnetBot?start=IVtest'
            api.return_value=dict(invoice_id=71,status='active',bot_invoice_url=url)
            invoice=await self.send('testbuy 5',nonce=menu['nonce'])
            self.assertEqual(invoice['test_url'],url)
            self.assertEqual(api.call_args.kwargs['amount'],'5')
            key=api.call_args.kwargs['payload']
            check='testcheck '+key
            self.assertIn(check,str(invoice['buttons']))
            await self.send('testbuy 5',nonce=menu['nonce'],status=409)
            item=dict(invoice_id=71,payload=key,asset='USDT',amount='5.00',status='paid')
            for attr,value in [('amount','6'),('asset','TON'),('payload','other'),('invoice_id',45)]:
                api.return_value={'items':[{**item,attr:value}]}
                await testnet_pay.screen(self.store,1,check)
                self.assertEqual(testnet_pay.balance(self.store.db,1),0)
            api.return_value={'items':[item]}
            result=await self.send(check,nonce=invoice['nonce'])
            self.assertIn('400',result['text'])
            await testnet_pay.screen(self.store,1,check)
            self.assertEqual(testnet_pay.balance(self.store.db,1),400)
            self.assertEqual(result['balance'],0)
            self.assertEqual(self.store.db.execute('SELECT count(*) FROM payments').fetchone()[0],0)
            _,kb=layout('',[('💳 Оплатить',url)],'key',{},'')
            self.assertEqual(kb.inline_keyboard[0][0].url,url)
            self.assertFalse(testnet_pay.valid_url('https://t.me/send?start=real'))

    async def test_invoice(self):
        panel=await self.send('/admin',admin=True)
        for label in ('Поддержка','@Banana_Help','Подтвердить'):
            action=label if panel['field'] else next(a for k,a in panel['buttons'] if label in k)
            panel=await self.send(action,admin=True)
        menu=await self.send('shop')
        self.assertIn('@Banana_Help',menu['text'])
        terms=await self.send('buy 10',nonce=menu['nonce'])
        self.bot.create_invoice_link.assert_not_awaited()
        order=await self.send('accept 10',nonce=terms['nonce'])
        self.assertTrue(order['invoice'])
        self.assertEqual(self.bot.create_invoice_link.await_args.kwargs['currency'],'XTR')
        self.assertIn('@Banana_Help',self.bot.create_invoice_link.await_args.kwargs['description'])
        self.assertEqual(order['balance'],0)
    async def test_mine_reveal(self):
        menu=await self.send('bonus')
        await self.send('daily',nonce=menu['nonce'])
        start=await self.send('mines 10')
        data=await self.send('play mines 10 3',nonce=start['nonce'])
        self.assertEqual(data['turn'],dict(game='mines',bet=10,count=3,opened=[]))
        self.assertIsNone(data['reveal'])
        bombs=self.store.load(1)['round']['bombs']
        final=await self.send(f'move {bombs[0]}',nonce=data['nonce'])
        self.assertIsNone(final['turn'])
        self.assertEqual(final['reveal']['bombs'],bombs)
        self.assertIsNone((await self.send('start'))['reveal'])

    async def test_hidden_card(self):
        from unittest.mock import patch
        menu=await self.send('bonus')
        await self.send('daily',nonce=menu['nonce'])
        start=await self.send('blackjack 10')
        with patch('games.rng.shuffle',return_value=None):
            data=await self.send('play blackjack 10 go',nonce=start['nonce'])
        self.assertIsNone(data['reveal'])
        self.assertEqual(len(data['turn']['dealer']),1)
        self.assertNotIn('deck',data['turn'])
        final=await self.send('move stand',nonce=data['nonce'])
        self.assertGreaterEqual(len(final['reveal']['dealer']),2)
        self.assertNotIn('deck',final['reveal'])
    async def test_ticket_flow(self):
        menu=await self.send('tickets',2)
        form=await self.send('support',2,nonce=menu['nonce'])
        self.assertEqual(form['field'],'support')
        await self.send('submit Где бонус?',2,nonce=form['nonce'])
        await self.send('submit Где бонус?',2,nonce=form['nonce'],status=409)
        panel=await self.send('/admin',admin=True)
        async def click(label):
            nonlocal panel
            panel=await self.send(next(v for k,v in panel['buttons'] if label in k),admin=True)
        await click('Тикеты')
        await click('№1')
        await click('Ответить')
        panel=await self.send('На главной',admin=True)
        await click('Подтвердить')
        menu=await self.send('tickets',2)
        reply=await self.send('ticket 1',2,nonce=menu['nonce'])
        self.assertIn('На главной',reply['text'])
        menu=await self.send('tickets',3)
        await self.send('ticket 1',3,nonce=menu['nonce'],status=409)

    async def test_tower_and_leaders(self):
        from unittest.mock import patch
        m=await self.send('bonus')
        await self.send('daily',nonce=m['nonce'])
        m=await self.send('tower 10')
        m=await self.send('play tower 10 go',nonce=m['nonce'])
        self.assertEqual(m['turn']['path'],[])
        with patch('games.rng.randrange',return_value=1):
            m=await self.send('move 0',nonce=m['nonce'])
        self.assertEqual(m['turn']['path'],[[0,1]])
        result=await self.send('move take',nonce=m['nonce'])
        self.assertEqual(result['balance'],14)
        self.assertIn('Ты · 1',(await self.send('leaders'))['text'])
    async def test_withdrawal_buttons(self):
        user=self.store.load(2)
        user['balance']=700
        with self.store.db:self.store.save(2,user)
        form=await self.send('withdraw',2)
        await self.send('submit 499',2,nonce=form['nonce'],status=422)
        offer=await self.send('submit 500',2,nonce=form['nonce'])
        self.assertEqual(offer['balance'],700)
        receipt=await self.send('reserve',2,nonce=offer['nonce'])
        self.assertEqual(receipt['balance'],200)
        await self.send('reserve',2,nonce=offer['nonce'],status=409)
        panel=await self.send('/admin',admin=True)
        for label in ('Выводы','№1','Одобрить','Подтвердить','Выводы','№1','Выдано вручную','Подтвердить'):
            panel=await self.send(next(v for k,v in panel['buttons'] if label in k),admin=True)
        self.assertEqual(panel['text'],'Выдано')
        self.assertEqual(self.store.load(2)['balance'],200)
        self.assertIn('Выдано',str((await self.send('tickets',2))['buttons']))
    async def test_slots_result_and_history(self):
        from unittest.mock import patch
        menu=await self.send('bonus')
        await self.send('daily',nonce=menu['nonce'])
        start=await self.send('slots 10')
        with patch('games.rng.choice',return_value='7️⃣'):
            result=await self.send('play slots 10 go',nonce=start['nonce'])
        self.assertEqual(result['reveal']['value'],['7️⃣']*3)
        self.assertEqual(result['balance'],500)
        self.assertIn('Ты · 500',(await self.send('jackpot'))['text'])
        self.assertEqual((await self.client.get('/assets/09slots.png')).status,200)

    async def test_transparent_emoji_assets(self):
        for i in range(25):
            async with self.client.get(f'/emoji/{i}.webp') as response:
                self.assertEqual(response.status,200)
                self.assertEqual(response.content_type,'image/webp')
                data=await response.read()
                self.assertEqual(data[8:16],b'WEBPVP8X')
                self.assertEqual(data[20] & 0x12,0x12)  # alpha and animation

    async def test_gold_artwork(self):
        names = 'crown balance blackjack chest coin darts dice leaders loss lucky mines plinko profile shop slots start tower win withdraw'
        for asset in ['gold-games', *('gold/' + name for name in names.split())]:
            async with self.client.get('/assets/' + asset + '.png') as response:
                self.assertEqual(response.status, 200, asset)
                self.assertEqual((await response.read())[:8], b'\x89PNG\r\n\x1a\n', asset)
