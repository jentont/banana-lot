from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from store import Store,HOME
from telegram_admin import Panel
from mimetypes import guess_type
import secrets,json,itertools,webbrowser,sys
files={'/':Path('demo.html')}
for d in ('emoji','assets'):
 for f in Path(d).iterdir():files['/'+f.as_posix()]=f
events=itertools.count(secrets.randbits(48))
def reset():
 global db,panel
 db=Store('admin-demo.sqlite3')
 panel=Panel(None,db,1,True)
 if not db.load(2).get('seen'):
  db.handle(2,'start',next(events),'BananaDemo')
 if db.load(1).get('seen'):return
 s=db.load(1)
 s['balance']=1000
 db.save(1,s)
reset()
class Handler(BaseHTTPRequestHandler):
 def reply(self,data,kind):
  self.send_response(200)
  self.send_header('Content-Type',kind)
  self.send_header('Content-Length',str(len(data)))
  self.end_headers()
  self.wfile.write(data)
 def do_GET(self):
  if self.path=='/file' and hasattr(self.server,'doc'):
   name,raw=self.server.doc
   self.send_response(200)
   self.send_header('Content-Disposition','attachment; filename="'+name+'"')
   self.send_header('Content-Type','application/octet-stream')
   self.end_headers()
   self.wfile.write(raw)
   return
  f=files.get(self.path)
  if not f:return self.send_error(404)
  self.reply(f.read_bytes(),guess_type(f.name)[0] or 'application/octet-stream')
 def do_POST(self):
  if self.headers.get('Origin')!=url:return self.send_error(403)
  action=self.rfile.read(min(8000,int(self.headers['Content-Length']))).decode(errors='ignore').strip() or 'start'
  if action.startswith('quick:'):
   panel.sessions.clear()
   action=action[6:]
  if action=='reset':
   with db.db:
    db.db.execute('delete from users where id=1')
   reset()
   action='start'
  if action=='admin' or action.startswith('adm:') or (panel.sessions.get(1,{}).get('input') and action!='start'):
   text,buttons,doc=panel.process(1,'/admin' if action=='admin' else action)
   if doc:self.server.doc=doc
   buttons.append(['‹ К игре','start'])
   section=panel.sessions.get(1,{}).get('section','home')
   banner=f'/assets/admin_{section}.png'
   return self.reply(json.dumps([text,buttons,banner,'download' if doc else 'panel']).encode(),'application/json')
  panel.sessions.clear()
  try:
   text,buttons,asset,_=db.handle(1,action,next(events),'BananaDemo')
   if asset=='invoice':
    db.check(1,text,buttons,'XTR')
    text='Демо без оплаты. '+db.credit(1,text,buttons,'XTR',text)
    buttons,asset=HOME,None
   if action in ('shop','balance'):text='Тестовое пополнение без оплаты.\n'+text.split('Покупая')[0]
   if action=='emoji':asset='emoji'
  except (ValueError,IndexError,KeyError,OverflowError):
   text,buttons,asset='Проверь ставку и баланс. Продолжить можно через /resume.',HOME,None
  src=next((k for k in files if k.startswith('/assets/') and Path(k).stem[2:]==asset),'')
  if asset in ('win','loss'):src='/assets/'+asset+'.gif'
  self.reply(json.dumps([text,buttons,src,asset]).encode(),'application/json')
url='http://127.0.0.1:8767'
if '--open' in sys.argv:webbrowser.open(url)
HTTPServer(('127.0.0.1',8767),Handler).serve_forever()

