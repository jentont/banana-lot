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
    async def test_store(self):
        menu=await self.send('bonus')
        await self.send('daily',nonce=menu['nonce'])
        start=await self.send('roulette 13')
        old=start['nonce']
        await self.send('play roulette 13 go',nonce=old)
        await self.send('play roulette 13 go',nonce=old,status=409)
        self.assertEqual(self.store.db.execute('select count(*) from rounds').fetchone()[0],1)
        self.assertEqual((await self.send('start'))['balance'],self.store.load(1)['balance'])
    async def test_invoice(self):
        menu=await self.send('shop')
        terms=await self.send('buy 10',nonce=menu['nonce'])
        self.bot.create_invoice_link.assert_not_awaited()
        order=await self.send('accept 10',nonce=terms['nonce'])
        self.assertTrue(order['invoice'])
        self.assertEqual(self.bot.create_invoice_link.await_args.kwargs['currency'],'XTR')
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
