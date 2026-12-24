"""Telegram Mini App, sharing the bot's store and event loop."""
import hashlib, hmac, json, os, secrets, time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from aiohttp import web
from telegram import LabeledPrice, MenuButtonWebApp, WebAppInfo
from telegram.error import TelegramError
from telegram_admin import Panel
import testnet_pay
from games import names
from store import Store, HOME

ROOT = Path(__file__).resolve().parent
FILES = {'/'+p.relative_to(ROOT).as_posix():p for folder in ('assets','assets/gold','assets/sections','emoji')
         for p in (ROOT/folder).iterdir() if p.suffix in ('.png','.jpg','.webm','.webp','.gif','.ttf')}
FILES['/']=ROOT/'mini.html'
FILES['/winter.css']=ROOT/'winter.css'
FILES['/winter.js']=ROOT/'winter.js'
CARDS={k:next(s for s in FILES if s.endswith(k+'.png') and s.startswith('/assets/0')) for k in ('start',*names) if k not in ('plinko','tower')}
CARDS.update(win='/assets/win.gif',loss='/assets/loss.gif')
NAV={'jackpot','withdraw','leaders','tickets','start','games','profile','bonus','shop','balance','terms','top','resume','last','help','ref','emoji'}

def identity(raw,token):
    try:
        pairs=parse_qsl(raw,strict_parsing=True,max_num_fields=40,keep_blank_values=True)
        data=dict(pairs)
        if len(pairs)!=len(data):raise ValueError()
        received=data.pop('hash')
        body='\n'.join(f'{k}={data[k]}' for k in sorted(data))
        key=hmac.digest(b'WebAppData',token.encode(),'sha256')
        if not hmac.compare_digest(hmac.new(key,body.encode(),'sha256').hexdigest(),received):
            raise ValueError()
        if not -60 <= time.time()-int(data['auth_date']) <= 3600:raise ValueError()
        uid=json.loads(data['user'])['id']
        if type(uid)!=int or uid<=0:raise ValueError()
        return uid
    except (ValueError,TypeError,KeyError,AttributeError):
        raise web.HTTPUnauthorized() from None

def application(store,bot,owners,origin,*,demo=False):
    if demo and bot is not None:raise ValueError('Demo requires an isolated bot')
    panel=Panel(bot,store,owners,demo)
    routes={}
    app=web.Application(client_max_size=32768)
    async def static(request):
        path=FILES.get(request.path)
        if not path:raise web.HTTPNotFound()
        headers={'Cache-Control':'no-cache','X-Content-Type-Options':'nosniff'}
        if path.suffix=='.webp':
            headers['Content-Type']='image/webp'
        return web.FileResponse(path,headers=headers)
    async def api(request):
        if request.headers.get('Origin')!=origin or request.content_type!='application/json':
            raise web.HTTPForbidden()
        try:
            body=await request.json()
        except ValueError:raise web.HTTPBadRequest()
        if not isinstance(body,dict):raise web.HTTPBadRequest()
        u=1 if demo else identity(body.get('auth',''),bot.token)
        action=body.get('action')
        if not isinstance(action,str) or not 1<=len(action)<=2000:raise web.HTTPBadRequest()
        admin=panel.allowed(u)
        section=field=invoice=link=test_url=None
        if body.get('admin'):
            if not admin:raise web.HTTPForbidden()
            text,buttons,doc=panel.process(u,action)
            state=panel.sessions.get(u,{})
            section=state.get('section','home')
            field=state.get('input')
            src='/assets/sections/admin.jpg' if section=='home' else '/assets/admin_'+section+'.png'
            if doc:
                filename,raw=doc
                if demo:
                    text='В демо файлы не отправляются.'
                else:
                    try:
                        await bot.send_document(u,raw,filename=filename,protect_content=filename!='description.png')
                        text='Файл отправлен в личный чат бота.'
                    except TelegramError:text='Не удалось доставить файл. Открой чат бота и повтори запрос.'
        else:
            nonce=None
            if action.startswith('submit '):
                nonce=body.get('nonce')
                if not nonce or not store.load(u).get('form'):raise web.HTTPConflict()
            elif action not in NAV and action not in names and not (len(action.split())==2 and action.split()[0] in names and action.split()[1].isascii() and action.split()[1].isdecimal()):
                nonce,valid=routes.get(u,('',set()))
                if not nonce or body.get('nonce')!=nonce or action not in valid:
                    raise web.HTTPConflict()
            try:
                text,buttons,asset,nonce=await store.handle_online(u,action,-1-secrets.randbits(61),
                    'BananaDemo' if demo else bot.username,nonce)
            except ValueError as exc:
                return web.json_response({'error':str(exc)},status=422)
            if not nonce:raise web.HTTPConflict()
            if asset=='invoice':
                key,n=text,buttons
                buttons,asset=HOME,None
                if demo:
                    store.check(u,key,n,'XTR')
                    text='Демо без списания Stars. '+store.credit(u,key,n,'XTR',key)
                else:
                    try:
                        invoice=await bot.create_invoice_link(title=f'{n} игровых бананов',description=store.terms,
                            payload=key,currency='XTR',prices=[LabeledPrice('Бананы',n)],provider_token='')
                        text=f'Счёт на {n} ⭐. Баланс изменится после подтверждения Telegram.'
                    except TelegramError:text='Не удалось создать счёт. Попробуй позже.'
            if action=='emoji' and not demo:link='https://t.me/addemoji/banana_yellow_v1_by_'+bot.username
            if action.startswith(('testbuy ','testcheck ')):
                test_url=next((v for _,v in buttons if testnet_pay.valid_url(v)),None)
                buttons=[pair for pair in buttons if pair[1]!=test_url]
            routes[u]=(nonce,{v for _,v in buttons})
            src=CARDS.get(asset)
            field=store.load(u).get('form')
        user=store.load(u)
        # Never expose hidden cards or mine positions during a live round.
        turn=None
        current=user.get('round')
        if not section and current and any(cmd.startswith('move ') for _,cmd in buttons):
            turn=dict(game=current['game'],bet=current['bet'])
            if current['game']=='tower':turn.update(path=current['path'])
            elif current['game']=='mines':
                turn.update(opened=current['opened'],count=len(current['bombs']))
            else:
                turn.update(player=current['player'],dealer=current['dealer'][:1])
        reveal=user.get('reveal') if not section else None
        return web.json_response(dict(turn=turn,reveal=reveal,text=text,buttons=buttons,src=src,section=section,field=field,
            nonce=routes.get(u,('',))[0],admin=admin,demo=demo,balance=user['balance'],streak=user['streak'],
            active=bool(user.get('round')),games=[(v,k) for k,v in names.items() if k not in store.config()['disabled']],
            invoice=invoice,link=link,test_url=test_url),headers={'Cache-Control':'no-store'})
    app.router.add_post('/api',api)
    app.router.add_get('/{path:.*}',static)
    return app

async def launch(bot,store,owners):
    url=os.getenv('MINI_APP_URL','').strip().rstrip('/')
    if not url:return
    parts=urlsplit(url)
    if parts.scheme!='https' or not parts.hostname or parts.path or parts.query or parts.fragment or parts.username:
        print('MINI_APP_URL must be an HTTPS origin without a path.')
        return
    runner=web.AppRunner(application(store,bot,owners,url),access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner,'0.0.0.0',int(os.getenv('PORT','8000'))).start()
        print('Mini App listening',flush=True)
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text='Играть',web_app=WebAppInfo(url=url)))
    except (OSError,ValueError,TelegramError) as exc:print('Mini App setup:',type(exc).__name__)
    return runner

if __name__=='__main__':
    demo_store=Store(':memory:')
    demo_store.handle(2,'start',1,'BananaDemo')
    demo_user=demo_store.load(1)
    demo_user['balance']=1000
    demo_store.save(1,demo_user)
    web.run_app(application(demo_store,None,1,'http://127.0.0.1:8777',demo=True),host='127.0.0.1',port=8777,access_log=None)
