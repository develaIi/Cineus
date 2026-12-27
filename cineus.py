"""Cineus 2 — offline-first Python desktop application with a local standalone browser UI."""
from __future__ import annotations
import re, io, base64, hashlib, datetime as dt, json, mimetypes, os, secrets, sys, tempfile, threading, traceback, webbrowser, time, logging, faulthandler
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, unquote, parse_qs
# Optional standalone portable data directory. No change to existing installed library.
if getattr(sys,'frozen',False) and not os.environ.get('CINEUS_DATA_DIR'):
    portable_dir=Path(sys.executable).resolve().parent
    if (portable_dir/'portable.flag').is_file(): os.environ['CINEUS_DATA_DIR']=str(portable_dir/'data')
from core import Store, ROOT, TYPES, STATUS, GENRES, DEFAULT_GENRES, effective, progress, identity, merge_episodes, regions, new_item, uid, mark_completed, reconcile_progress, display
from providers import Online
from network import NetworkError, redact, valid_poster
from PIL import Image
from browser_window import run_window

UI=Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'ui'
TOKEN=secrets.token_urlsafe(32)
WRITE=threading.RLock()
THUMB_LOCK=threading.Lock()
REMOTE_SLOTS=threading.BoundedSemaphore(4)
CHECK_LOCK=threading.Lock()
LOG=logging.getLogger('cineus')
START=time.monotonic()
LAST_HEARTBEAT=START
READY=False
STOP=threading.Event()
EXTERNAL=False
APP_WINDOW=False
UI_READY=threading.Event()
HTTP_DONE=threading.Event()
EXIT_REQUESTED=threading.Event()
PAGE_LOCK=threading.Lock()
PAGE_ID=""
PAGE_CLOSED_AT=None

def init_log():
    ROOT.mkdir(parents=True,exist_ok=True)
    from logging.handlers import RotatingFileHandler
    h=RotatingFileHandler(ROOT/'runtime.log',maxBytes=512_000,backupCount=2,encoding='utf-8')
    h.setFormatter(logging.Formatter('%(asctime)s %(threadName)s %(levelname)s %(message)s'))
    LOG.addHandler(h); LOG.setLevel(logging.INFO)
    LOG.info('Cineus 2.9 startup; platform=%s',sys.platform)

def watchdog(server):
    last_dump=0
    while not STOP.wait(5):
        now=time.monotonic(); age=now-LAST_HEARTBEAT
        with PAGE_LOCK:
            closed=PAGE_CLOSED_AT is not None and now-PAGE_CLOSED_AT>5
        if EXTERNAL and closed:
            LOG.info('Browser page closed; stopping Cineus');EXIT_REQUESTED.set();server.shutdown();return
        if age>30 and now-last_dump>60:
            last_dump=now; LOG.warning('UI heartbeat absent for %.0f seconds; ready=%s',age,READY)
            try:
                with (ROOT/'threads.log').open('w',encoding='utf-8') as f:
                    faulthandler.dump_traceback(file=f,all_threads=True)
            except OSError:pass
        if EXTERNAL and not APP_WINDOW and age>600:
            LOG.info('External browser inactive; stopping local server');server.shutdown();return

def background_backup():
    if STOP.wait(20):return
    try:
        s=Store(initialize=False)
        try:s.auto_backup();LOG.info('Daily backup check complete')
        finally:s.db.close()
    except Exception as e:LOG.warning('Backup failed: %s',type(e).__name__)

NETWORK_DEFAULTS=dict(tmdb_key='',kp_key='',proxy_mode='system',proxy_url='',provider='auto',public_proxy_url='',public_proxy_provider='')
def make_online(s,overrides=None):
    cfg={k:s.get(k,v) for k,v in NETWORK_DEFAULTS.items()}
    cfg.update({k:v for k,v in (overrides or {}).items() if k in NETWORK_DEFAULTS})
    return Online(cfg['tmdb_key'],cfg['kp_key'],cfg['proxy_mode'],cfg['proxy_url'],s.get('lang','ru'),cfg['provider'],cfg['public_proxy_url'],cfg['public_proxy_provider'])

def decorate(x):
    return dict(x,score=effective(x),progress=list(progress(x)),regions=list(regions(x['countries'])))

def release_check(store,online):
    count=0; checked=0; errors=0; skipped=0; results=[]; unavailable={}
    for x in store.all():
        if x['staged'] or x['status'] not in ('watched','watching','planned'): continue
        label=display(x,online.lang); provider=x['source'].split('_')[0]
        if not x['source'] or (provider=='tmdb' and not online.key) or (provider=='kp' and not online.kp_key):
            skipped+=1; results.append(dict(id=x['id'],title=label,state='skipped',reason='manual' if not x['source'] else 'missing')); continue
        if provider in unavailable:
            skipped+=1; results.append(dict(id=x['id'],title=label,state='skipped',reason=unavailable[provider])); continue
        try:
            new=online.details(x,False)
            if x['kind']=='movie' and x['status']=='watched' and (provider=='kp' or x.get('collection_id') or new.get('collection_id')):
                related=online.related(dict(x,collection_id=new.get('collection_id') or x.get('collection_id')),True)
                new['release']['sequel_ids']=sorted(str(z['source_id']) for z in related if z.get('source_id') and (z.get('year') or 0)>=(x.get('year') or 0) and z.get('relation') not in ('PREQUEL','Prequel'))
        except NetworkError as e:
            if e.code in ('connection','timeout','proxy','tls','auth','forbidden','quota','server','config'):unavailable[provider]=e.code
            errors+=1; results.append(dict(id=x['id'],title=label,state='error',reason=str(e))); continue
        except Exception:
            errors+=1; results.append(dict(id=x['id'],title=label,state='error',reason='response')); continue
        with WRITE:
            x=store.by_id(x['id'])
            if not x: continue
            a=x['release']; b=new['release']; reasons=[]
            if b.get('next') and a.get('next')!=b['next']: reasons.append((f"Дата релиза: {b['next']}",f"Release date: {b['next']}"))
            if a and ((b.get('last_number') not in ('0:0',None,'') and a.get('last_number')!=b['last_number']) or ('aired_count' in a and b.get('aired_count',0)>a.get('aired_count',0))): reasons.append(('Вышла новая серия.','A newly aired episode was reported.'))
            if a and (b.get('seasons',0)>a.get('seasons',0) or b.get('count',0)>a.get('count',0)): reasons.append(('Обновилось количество сезонов или серий.','Season or episode count increased.'))
            if 'sequel_ids' in a and set(b.get('sequel_ids',[]))-set(a.get('sequel_ids',[])): reasons.append(('Найдено новое связанное продолжение.','New related sequel found.'))
            today=dt.date.today().isoformat()
            if a.get('next') and (x.get('release_checked_on') or x['added'][:10])<a['next']<=today and x['kind']=='movie' and x['status']=='planned': reasons.append(('Наступила указанная дата релиза.','The listed release date has passed.'))
            for ru,en in reasons: store.notify(x['id'],{'ru':ru,'en':en}); count+=1
            x['release_checked_on']=today; x['release']={**a,**b}; x['relations']=new.get('relations',x['relations']); x['seasons']=merge_episodes(x['seasons'],new['seasons']); reconcile_progress(x); store.save(x); checked+=1
            results.append(dict(id=x['id'],title=label,state='checked',news=len(reasons)))
    if checked: store.set('last_check',dt.date.today().isoformat())
    report=dict(checked=checked,count=count,errors=errors,skipped=skipped,results=results,date=dt.datetime.now().isoformat(timespec='seconds'))
    store.set('last_report',report)
    return report

def dispatch(s,action,p):
    if action=='heartbeat':return True # in-process UI test bridge; HTTP handles without SQLite
    if action=='notification_state':return dict(notifications=s.notifications(),last_check=s.get('last_check',''),last_report=s.get('last_report',{}))
    if action=='state':
        return dict(items=[decorate(x) for x in s.all()],settings={k:s.get(k,v) for k,v in dict(theme='dark',lang='ru',accent='#3478f6',auto_updates=True,collections=[],motion=True,sidebar_hidden=False,last_check='',last_report={},**NETWORK_DEFAULTS).items()},notifications=s.notifications(),genres=GENRES,default_genres=DEFAULT_GENRES,types=TYPES,statuses=STATUS,folder=str(s.root),today=dt.date.today().isoformat())
    online=make_online(s)
    if action=='save':
        x=p['item']; x.pop('score',None); x.pop('progress',None); x.pop('regions',None)
        if p.get('image'): x['poster']=s.put_cover(base64.b64decode(p['image'],validate=True))
        elif not x.get('poster') and p.get('download') and (x.get('poster_url') or x.get('source')=='shiki'):
            data,url=online.cover_data(x)
            if data:
                try:x['poster']=s.put_cover(data); x['poster_url']=url
                except (OSError,ValueError,Image.DecompressionBombError):pass
        with WRITE:
            old=s.by_id(x.get('id'))
            if old and identity(old)==identity(x) and identity(old) and old['release']!=x.get('release'):
                x['release']=old['release'];x['release_checked_on']=old.get('release_checked_on','');x['relations']=old['relations'];x['seasons']=merge_episodes(x.get('seasons',[]),old['seasons'])
                if old['status']=='watching' and x.get('status')=='watched' and not p.get('mark_completed'): x['status']='watching'
            if p.get('mark_completed') and x.get('status')=='watched': mark_completed(x)
            return decorate(s.save(x))
    if action=='repair_cover':
        x=s.by_id(p['id'])
        if not x:raise ValueError('Title not found')
        if s.cover(x['poster']):return decorate(x)
        data,url=online.cover_data(x)
        if not data:raise ValueError('Обложка пока недоступна. Попробуйте позже или выберите файл.' if online.lang=='ru' else 'Poster unavailable. Try later or choose a file.')
        with WRITE:
            # Re-read after the network request: preserve concurrently edited fields.
            x=s.by_id(p['id'])
            if not x:raise ValueError('Title not found')
            if not s.cover(x['poster']):
                x['poster']=s.put_cover(data); x['poster_url']=url; x['poster_disabled']=False; x=s.save(x)
            return decorate(x)
    if action=='alternatives': return online.alternatives(p['item'])
    if action=='fetch_cover':
        data,_=online.cover_data(dict(poster_url=p['url'],source='',source_id=''))
        if not data:raise ValueError('Не удалось загрузить обложку. / Poster download failed.')
        return base64.b64encode(data).decode()
    if action=='delete':
        with WRITE: s.delete(p['id'])
        return True
    if action=='settings':
        if 'proxy_mode' in p and p['proxy_mode'] not in ('system','direct','custom'): raise ValueError('Invalid proxy mode')
        if 'public_proxy_provider' in p and p['public_proxy_provider'] not in ('','TMDB','Kinopoisk','TVmaze','Shikimori'): raise ValueError('Invalid public proxy provider')
        if 'public_proxy_url' in p and p['public_proxy_url']:
            from public_proxy import validate_proxy
            if not all(map(validate_proxy,p['public_proxy_url'].split(','))): raise ValueError('Invalid public proxy')
        if 'provider' in p and p['provider'] not in ('auto','tmdb','kp','maze'): raise ValueError('Invalid provider')
        with WRITE:
            for k,v in p.items():
                if k in ('theme','lang','accent','auto_updates','collections','motion','sidebar_hidden') or k in NETWORK_DEFAULTS: s.set(k,v)
        return True
    if action=='search': return online.search_info(p['query'],p['kind'],p['lang'],p.get('provider'))
    if action=='find_proxy':
        from public_proxy import find_proxy
        result=find_proxy(p['provider'])
        return result
    if action=='diagnostics':
        online=make_online(s,p.get('settings',{})); provider=p['provider']
        try: online.diagnostics(provider); return dict(ok=True,provider=provider)
        except NetworkError as e: return dict(ok=False,provider=provider,code=e.code,message=str(e))
    if action=='details': return online.details(p['item'])
    if action=='refresh':
        x=p['item']; a=online.details(x)
        with WRITE:
            x=s.by_id(x['id'])
            if not x: raise ValueError('Title not found')
            x['seasons']=merge_episodes(x['seasons'],a['seasons']); x['release']={**x['release'],**a['release']}; x['relations']=a['relations']; reconcile_progress(x)
            return decorate(s.save(x))
    if action=='related': return online.related(p['item'],p.get('continuations',False))
    if action=='recommendations': return online.recommendations([x for x in s.all() if not x['staged']])
    if action=='continuations':
        xs=[x for x in s.all() if not x['staged']]; existing={identity(x) for x in xs}; out={}; errors=[]
        for x in [x for x in xs if x['source'] and x['status']=='watched' and (x['kind']=='anime' or x.get('collection_id') or x['source'].startswith('kp_'))][:20]:
            try:
                for z in online.related(x,True):
                    if identity(z) not in existing and (z['kind']!='anime' or z.get('relation')=='Sequel'): out[identity(z)]=z
            except Exception as e: errors.append(str(e))
        if not out and errors: raise ValueError(errors[0])
        return list(out.values())
    if action=='check':
        if not CHECK_LOCK.acquire(blocking=False):return dict(checked=0,count=0,errors=0,busy=True)
        try:return release_check(s,online)
        finally:CHECK_LOCK.release()
    if action=='read_notifications':
        with WRITE: s.read_notifications()
        return True
    if action=='accept_all':
        with WRITE:
            for x in s.all():
                if x['staged']: x['staged']=False; s.save(x)
        return True
    if action in ('export','backup','import','restore'):
        ext='.xlsx' if action in ('export','import') else '.zip'
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/('Cineus'+ext)
            with WRITE:
                if action=='export': s.export_excel(path)
                elif action=='backup': s.backup(path)
                else:
                    path.write_bytes(base64.b64decode(p['data'],validate=True))
                    if action=='restore': s.backup(s.backups/('before-restore-'+uid()+'.zip')); return s.restore(path)
                    return s.import_excel(path)
            return dict(name=path.name,data=base64.b64encode(path.read_bytes()).decode())
    if action=='open_link':
        urls={'tmdb':'https://www.themoviedb.org/settings/api','kp':'https://kinopoiskapiunofficial.tech/','maze':'https://www.tvmaze.com/api'}
        if p.get('site') not in urls:raise ValueError('Unknown website')
        return webbrowser.open(urls[p['site']])
    if action=='folder':
        if sys.platform=='win32': os.startfile(s.root)
        else: __import__('subprocess').Popen(['xdg-open',str(s.root)])
        return True
    raise ValueError('Unknown action')

class Handler(BaseHTTPRequestHandler):
    timeout=15
    def log_message(self,*a): pass
    def handle(self):
        try: super().handle()
        except (BrokenPipeError,ConnectionResetError,TimeoutError):pass
    def reply(self,data,typ='application/json',status=200,cache='no-store'):
        self.send_response(status); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control',cache); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: https://image.tmdb.org https://cdn.myanimelist.net https://cdn.myanimelist.net.cn; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        path=unquote(urlparse(self.path).path)
        if path=='/':
            global PAGE_ID,PAGE_CLOSED_AT
            with PAGE_LOCK:
                PAGE_ID=secrets.token_urlsafe(16);PAGE_CLOSED_AT=None;page=PAGE_ID
            return self.reply((UI/'index.html').read_text(encoding='utf-8').replace('__TOKEN__',TOKEN).replace('__PAGE__',page).replace('__EXTERNAL__','1' if EXTERNAL else '0').replace('__SAFE__','0').encode(),'text/html; charset=utf-8')
        if path=='/favicon.ico':return self.reply((UI/'favicon.ico').read_bytes(),'image/x-icon',cache='private, max-age=86400')
        if path in ('/style.css','/app.js'): return self.reply((UI/path[1:]).read_bytes(), 'text/css' if path.endswith('css') else 'application/javascript')
        if path=='/remote-cover':
            args=parse_qs(urlparse(self.path).query); url=args.get('url',[''])[0]
            shiki_id=args.get('shiki',[''])[0]
            if not re.fullmatch(r'[0-9]{1,10}',shiki_id):shiki_id=''
            if args.get('token',[''])[0]!=TOKEN or (not valid_poster(url) and not shiki_id):return self.reply(b'Not found','text/plain',404)
            if not valid_poster(url):url=''
            cache=ROOT/'online-thumbnails'; cache.mkdir(parents=True,exist_ok=True)
            dest=cache/(hashlib.sha256((url+'|'+shiki_id).encode()).hexdigest()+'.jpg')
            if dest.is_file():return self.reply(dest.read_bytes(),'image/jpeg',cache='private, max-age=86400')
            if not REMOTE_SLOTS.acquire(timeout=12):return self.reply(b'Busy','text/plain',503)
            try:
                s=Store(initialize=False)
                # tmdb_api_images is only reachable for tmdb_* sources with a numeric id; pass them through.
                source='tmdb_movie' if re.fullmatch(r'[0-9]{1,10}',args.get('tmdb',[''])[0]) else ('shiki' if shiki_id else '')
                try:data,_=make_online(s).cover_data(dict(poster_url=url,source=source,source_id=args.get('tmdb',[''])[0] if source=='tmdb_movie' else shiki_id))
                finally:s.db.close()
            except Exception as e:
                LOG.warning('Remote poster failed: %s',type(e).__name__);return self.reply(b'Not available','text/plain',404)
            finally:REMOTE_SLOTS.release()
            if not data:return self.reply(b'Not available','text/plain',404)  # never cache negative results
            try:
                with Image.open(io.BytesIO(data)) as im:
                    if im.width*im.height>20_000_000:raise ValueError('Image too large')
                    im.thumbnail((400,600)); buf=io.BytesIO(); im.convert('RGB').save(buf,format='JPEG',quality=83)
                data=buf.getvalue()
                with THUMB_LOCK:
                    if not dest.exists():
                        temp=dest.with_suffix('.tmp'); temp.write_bytes(data); temp.replace(dest)
                    files=sorted(cache.glob('*.jpg'),key=lambda f:f.stat().st_mtime)
                    for old in files[:-300]:old.unlink(missing_ok=True)
                return self.reply(data,'image/jpeg',cache='private, max-age=86400')
            except (OSError,ValueError,Image.DecompressionBombError):return self.reply(b'Invalid image','text/plain',404)
        if path.startswith(('/cover/','/thumb/')):
            name=path.rsplit('/',1)[1]; p=ROOT/'covers'/name
            if name and p.is_file() and p.suffix.lower() in ('.jpg','.jpeg','.png','.webp'):
                if path.startswith('/thumb/'):
                    # Disk cache: one compact derivative per immutable cover name.
                    cache=ROOT/'thumbnails'; cache.mkdir(exist_ok=True)
                    dest=cache/(name+'.jpg')
                    try:
                        if not dest.exists() or dest.stat().st_mtime_ns<p.stat().st_mtime_ns:
                            with Image.open(p) as im:
                                if im.width*im.height>20_000_000:raise ValueError('Image too large')
                                im.thumbnail((400,600)); buf=io.BytesIO(); im.convert('RGB').save(buf,format='JPEG',quality=85)
                            temp=dest.with_name(dest.name+'.'+uid()+'.tmp')
                            try:
                                temp.write_bytes(buf.getvalue())
                                with THUMB_LOCK:
                                    if not dest.exists() or dest.stat().st_mtime_ns<p.stat().st_mtime_ns:temp.replace(dest)
                            finally:temp.unlink(missing_ok=True)
                        return self.reply(dest.read_bytes(),'image/jpeg',cache='private, max-age=86400')
                    except (OSError,ValueError,Image.DecompressionBombError):
                        return self.reply(b'Invalid image','text/plain',404)
                return self.reply(p.read_bytes(),mimetypes.guess_type(p)[0] or 'image/jpeg',cache='private, max-age=86400')
        self.reply(b'Not found','text/plain',404)
    def do_POST(self):
        if self.path!='/api' or self.headers.get('X-Cineus-Token')!=TOKEN or self.headers.get('Origin') not in (None,f'http://127.0.0.1:{self.server.server_port}'): return self.reply(b'Forbidden','text/plain',403)
        global LAST_HEARTBEAT,READY,PAGE_CLOSED_AT
        s=None; action='unknown'; started=time.monotonic()
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=180_000_000: raise ValueError('Invalid request size')
            d=json.loads(self.rfile.read(size)); action=d['action']
            if action=='page_closed' and EXTERNAL:
                with PAGE_LOCK:
                    if d.get('payload',{}).get('page')==PAGE_ID:PAGE_CLOSED_AT=time.monotonic()
                return self.reply(b'{"ok":true,"data":true}')
            if action=='heartbeat':
                with PAGE_LOCK:
                    if d.get('payload',{}).get('page')==PAGE_ID:PAGE_CLOSED_AT=None
                LAST_HEARTBEAT=time.monotonic()
                if not READY:READY=True;LOG.info('UI heartbeat received')
                UI_READY.set()
                return self.reply(b'{"ok":true,"data":true}')
            if action=='exit_external' and EXTERNAL:
                self.reply(b'{"ok":true,"data":true}');EXIT_REQUESTED.set();threading.Thread(target=self.server.shutdown,daemon=True).start();return
            s=Store(initialize=False); result=dispatch(s,action,d.get('payload',{})); self.reply(json.dumps({'ok':True,'data':result},ensure_ascii=False).encode())
            if action=='state':LOG.info('Library state served in %.2fs',time.monotonic()-started)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):return
        except Exception as e:
            LOG.warning('API failure: %s',type(e).__name__)
            try:message=redact(str(e),*[s.get(k,'') for k in ('tmdb_key','kp_key','proxy_url','public_proxy_url')] if s else [])
            except Exception:message='Operation failed.'
            if isinstance(e,NetworkError):message=str(e)
            if not isinstance(e,(ValueError,FileNotFoundError)):message='Не удалось выполнить операцию. / Operation failed.'
            self.reply(json.dumps({'ok':False,'error':message},ensure_ascii=False).encode())
        finally:
            if s: s.db.close()

def main():
    global EXTERNAL,APP_WINDOW,LAST_HEARTBEAT,READY
    init_log()
    # Separate instance lock protects the same SQLite library. OS releases it on crash.
    lock=(ROOT/'instance.lock').open('a+b')
    try:
        if sys.platform=='win32':
            import msvcrt
            lock.seek(0,2)
            if lock.tell()==0:lock.write(b'0');lock.flush()
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        LOG.warning('Another Cineus instance is running')
        if sys.platform=='win32':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,'Close the existing Cineus process first. / Сначала закройте уже запущенный Cineus.','Cineus',0x30)
        lock.close();return
    server=None; http_thread=None
    try:
        s=Store();s.db.close()
        LOG.info('Database initialized')
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
        url=f'http://127.0.0.1:{server.server_port}/'
        # --browser is the headless test/server mode; external-browser is the known working fallback.
        EXTERNAL='--browser' not in sys.argv
        APP_WINDOW=EXTERNAL and '--external-browser' not in sys.argv
        LAST_HEARTBEAT=time.monotonic()
        def serve():
            try:server.serve_forever()
            finally:HTTP_DONE.set();EXIT_REQUESTED.set()
        http_thread=threading.Thread(target=serve,daemon=True,name='local-http');http_thread.start()
        threading.Thread(target=watchdog,args=(server,),daemon=True,name='watchdog').start()
        threading.Thread(target=background_backup,daemon=True,name='backup').start()
        if not EXTERNAL:
            LOG.info('Local server test mode');print(url,flush=True);HTTP_DONE.wait();return
        if APP_WINDOW:
            if run_window(url,ROOT,UI_READY,EXIT_REQUESTED,LOG):return
            APP_WINDOW=False;READY=False;UI_READY.clear();LAST_HEARTBEAT=time.monotonic()
        LOG.info('Browser renderer selected')
        if not webbrowser.open(url):raise RuntimeError('No default browser')
        HTTP_DONE.wait()
    except Exception:
        (ROOT/'startup-error.log').write_text(traceback.format_exc(),encoding='utf-8')
        LOG.exception('Startup failed')
        if sys.platform=='win32':
            import ctypes; ctypes.windll.user32.MessageBoxW(None,'Cineus could not open. See runtime.log.','Cineus',0x10)
        else:raise
    finally:
        STOP.set()
        if server:
            if http_thread and http_thread.is_alive():server.shutdown();http_thread.join(timeout=3)
            server.server_close()
        lock.close();LOG.info('Cineus exited')
if __name__=='__main__': main()
