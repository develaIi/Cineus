"""Cineus storage, scoring, import/export and data model."""
from __future__ import annotations
import os, json, sqlite3, uuid, datetime as dt, math, shutil, zipfile, base64, io, re
from pathlib import Path
from collections import Counter
from PIL import Image, ImageOps

ROOT = Path(os.environ.get('CINEUS_DATA_DIR') or (Path(os.environ.get('LOCALAPPDATA', Path.home()/'.local'/'share'))/'Cineus'))
TYPES = {'movie':('Фильм','Movie'),'tv':('Сериал','TV series'),'anime':('Аниме','Anime')}
STATUS = {'watched':('Просмотрено','Completed'),'watching':('Сейчас смотрю','Watching'),'planned':('В планах','Planned'),'paused':('Отложено','On hold'),'dropped':('Брошено','Dropped')}
from genre_catalog import GENRES, DEFAULT_GENRES, canonical_genres, key as genre_key
EUROPE=set('AL AD AT BY BE BA BG HR CY CZ DK EE FI FR DE GR HU IS IE IT XK LV LI LT LU MT MD MC ME NL MK NO PL PT RO SM RS SK SI ES SE CH UA GB VA'.split())

def now(): return dt.datetime.now().isoformat(timespec='seconds')
def uid(): return uuid.uuid4().hex

def clean_list(value):
    if isinstance(value,str): value=re.split(r'[,;\n]+',value)
    if not isinstance(value,list): return []
    return list(dict.fromkeys(str(x).strip() for x in value if str(x).strip()))

def rating(x):
    try:
        f=float(x)
        return f if math.isfinite(f) and 1<=f<=10 else None
    except (TypeError,ValueError): return None

def half(x): return math.floor(x*2+0.5)/2

def effective(item):
    r=rating(item.get('rating'))
    if r is not None: return r
    ratings=[rating(e.get('rating')) for s in item.get('seasons',[]) for e in s.get('episodes',[])]
    ratings=[r for r in ratings if r is not None]
    return half(sum(ratings)/len(ratings)) if ratings else None

def season_rating(s):
    rs=[rating(e.get('rating')) for e in s.get('episodes',[])]; rs=[r for r in rs if r is not None]
    return sum(rs)/len(rs) if rs else None

def progress(item):
    es=[e for s in item.get('seasons',[]) for e in s.get('episodes',[])]
    return sum(bool(e.get('watched')) for e in es),len(es)

def ep(number,title='',title_ru='',air_date='',runtime=0):
    return dict(number=int(number),title=title or '',title_ru=title_ru or '',air_date=air_date or '',runtime=runtime or 0,watched=False,rating=None)

def new_item(kind='movie'):
    return dict(id=uid(),kind=kind,title='',title_ru='',original_title='',year=0,genres=[],countries=[],director=[],cast=[],tags=[],collections=[],status='planned',rating=None,poster='',poster_url='',description='',description_ru='',notes='',runtime=0,seasons=[],source='',source_id='',relations=[],links=[],release={},added=now(),updated=now(),staged=False)

def normalize(raw):
    if not isinstance(raw,dict): raise ValueError('Invalid entry')
    x=new_item(); x.update(raw)
    if x['kind'] not in TYPES: x['kind']='movie'
    legacy_waiting=x['status']=='waiting'
    if legacy_waiting: x['status']='watched'
    if x['status'] not in STATUS: x['status']='planned'
    for key in ('genres','countries','director','cast','tags','collections','links'): x[key]=clean_list(x.get(key))
    x['genres']=canonical_genres(x['genres'])
    x['countries']=[g.upper() for g in x['countries']]
    x['rating']=rating(x['rating']); x['id']=str(x['id'])
    for k in ('title','title_ru','original_title','poster','poster_url','description','description_ru','notes','source','source_id','added','updated'): x[k]=str(x.get(k) or '')
    try: x['year']=max(0,int(x['year'] or 0)); x['runtime']=max(0,int(x['runtime'] or 0))
    except (ValueError,TypeError): x['year']=x['runtime']=0
    if not (x['title'].strip() or x['title_ru'].strip()): raise ValueError('Title is required')
    seasons=[]
    for s in x.get('seasons') or []:
        if not isinstance(s,dict): continue
        try: n=int(s['number'])
        except (ValueError,TypeError,KeyError): continue
        eps={}
        for e in s.get('episodes') or []:
            if not isinstance(e,dict): continue
            try: en=int(e['number']); z=ep(en)
            except (ValueError,TypeError,KeyError): continue
            if en<1: continue
            z.update(e); z['number']=en; z['rating']=rating(z.get('rating')); z['watched']=bool(z.get('watched') or z['rating'] is not None); eps[en]=z
        seasons.append(dict(number=n,title=str(s.get('title') or ''),episodes=sorted(eps.values(),key=lambda z:z['number'])))
    x['seasons']=sorted({s['number']:s for s in seasons}.values(),key=lambda s:s['number']) if x['kind']!='movie' else []
    x['relations']=[z for z in (x.get('relations') or []) if isinstance(z,dict)]; x['release']=x['release'] if isinstance(x['release'],dict) else {}
    x['staged']=bool(x['staged']); return reconcile_progress(x) if legacy_waiting else x

def mark_completed(x):
    if x['kind']!='movie':
        for season in x['seasons']:
            for episode in season['episodes']: episode['watched']=True
    return x

def reconcile_progress(x):
    # A new or manually unchecked episode must not be silently marked watched.
    a,n=progress(x)
    if x['status']=='watched' and a<n: x['status']='watching'
    return x

def merge_episodes(old,new):
    """Keep every watched flag, rating, and manually entered episode."""
    result={s['number']:json.loads(json.dumps(s)) for s in old}
    for s in new:
        if s['number'] not in result: result[s['number']]=json.loads(json.dumps(s)); continue
        target=result[s['number']]; episodes={e['number']:e for e in target['episodes']}
        for e in s['episodes']:
            if e['number'] not in episodes: episodes[e['number']]=dict(e)
            else:
                for key in ('title','title_ru','air_date','runtime'):
                    if not episodes[e['number']].get(key) and e.get(key): episodes[e['number']][key]=e[key]
        target['episodes']=sorted(episodes.values(),key=lambda z:z['number'])
    return sorted(result.values(),key=lambda s:s['number'])

def display(x,lang='ru'): return (x.get('title_ru') if lang=='ru' else x.get('title')) or x.get('title') or x.get('title_ru') or '—'

def regions(countries):
    c=set(countries); out=set()
    if c & {'US','CA'}: out.add('NA')
    if 'RU' in c: out.add('RU')
    if 'JP' in c: out.add('JP')
    if c & EUROPE: out.add('EU')
    if c-({'US','CA','RU','JP'}|EUROPE): out.add('OTHER')
    return out

def fmt_score(s): return '—' if s is None else f'{s:g}'

def identity(x): return (x.get('source'),str(x.get('source_id'))) if x.get('source') and x.get('source_id') else None

def match(x,kind='',status='',genres=(),minimum=0,maximum=10,year_min=0,year_max=9999,region='',director='',actor='',tags='',query='',collection='',staged=False):
    if bool(x['staged'])!=staged: return False
    if kind and x['kind']!=kind or status and x['status']!=status: return False
    expanded=set(canonical_genres(x['genres']))
    if 'Sci-Fi & Fantasy' in expanded: expanded.update(('Science Fiction','Fantasy'))
    if 'Action & Adventure' in expanded: expanded.update(('Action','Adventure'))
    if not {genre_key(g) for g in canonical_genres(genres)}<={genre_key(g) for g in expanded}: return False
    r=effective(x)
    if (minimum>0 or maximum<10) and (r is None or not minimum<=r<=maximum): return False
    if (year_min>0 or year_max<9999) and not year_min<=x['year']<=year_max: return False
    if region and region not in regions(x['countries']): return False
    if director.casefold() not in ', '.join(x['director']).casefold(): return False
    if actor.casefold() not in ', '.join(x['cast']).casefold(): return False
    if tags.casefold() not in ', '.join(x['tags']).casefold(): return False
    if query.casefold() not in ' '.join(x.get(k,'') for k in ('title','title_ru','original_title')).casefold(): return False
    return not collection or collection in x['collections']

class Store:
    def __init__(self,root=ROOT,initialize=True):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True)
        self.covers=self.root/'covers'; self.covers.mkdir(exist_ok=True)
        self.backups=self.root/'backups'; self.backups.mkdir(exist_ok=True)
        self.db=sqlite3.connect(self.root/'cineus.sqlite3',timeout=5); self.db.execute('PRAGMA busy_timeout=5000')
        if not initialize: return
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('CREATE TABLE IF NOT EXISTS media(id TEXT PRIMARY KEY, payload TEXT NOT NULL); CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL); CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY,payload TEXT NOT NULL);'); self.db.commit()
        if not self.get('status_migration_29',False):
            rows=self.db.execute('SELECT id,payload FROM media').fetchall()
            with self.db:
                for i,raw in rows:
                    x=json.loads(raw)
                    if x.get('status') in ('waiting','watched'):
                        old=x['status']; x=normalize(x)
                        if old=='waiting': x=reconcile_progress(x)
                        else: x=mark_completed(x)
                        self.db.execute('UPDATE media SET payload=? WHERE id=?',(json.dumps(x,ensure_ascii=False),i))
                self.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('status_migration_29','true'))
    def get(self,key,default=None):
        r=self.db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone(); return json.loads(r[0]) if r else default
    def set(self,key,value):
        self.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,json.dumps(value,ensure_ascii=False))); self.db.commit()
    def all(self): return [normalize(json.loads(r[0])) for r in self.db.execute('SELECT payload FROM media')]
    def by_id(self,i):
        r=self.db.execute('SELECT payload FROM media WHERE id=?',(i,)).fetchone()
        return normalize(json.loads(r[0])) if r else None
    def save(self,x):
        x=normalize(x); old=self.by_id(x['id'])
        if x['status']=='watched' and (not old or old['status']!='watched'): mark_completed(x)
        else: reconcile_progress(x)
        old_poster=old['poster'] if old else ''
        x['updated']=now(); self.db.execute('INSERT OR REPLACE INTO media VALUES(?,?)',(x['id'],json.dumps(x,ensure_ascii=False))); self.db.commit()
        if old_poster!=x['poster']:self.drop_cover(old_poster)
        return x
    def delete(self,i):
        old=self.by_id(i); self.db.execute('DELETE FROM media WHERE id=?',(i,)); self.db.commit()
        if old:self.drop_cover(old['poster'])
    def drop_cover(self,name):
        p=self.cover(name)
        if p and not any(x['poster']==name for x in self.all()):
            p.unlink(missing_ok=True); (self.root/'thumbnails'/(p.name+'.jpg')).unlink(missing_ok=True)
    def cover(self,filename):
        p=self.covers/Path(str(filename)).name
        return p if filename and p.is_file() else None
    def put_cover(self,data):
        if isinstance(data,(str,Path)):
            with open(data,'rb') as f: data=f.read(25_000_001)
        if len(data)>25_000_000: raise ValueError('Image too large (25 MB max)')
        with Image.open(io.BytesIO(data)) as im:
            im=ImageOps.exif_transpose(im).convert('RGB'); im.thumbnail((1000,1500)); name=uid()+'.jpg'; im.save(self.covers/name,quality=90)
        return name
    def notifications(self): return [json.loads(r[0]) for r in self.db.execute('SELECT payload FROM notifications ORDER BY rowid DESC')]
    def notify(self,mid,message):
        x=dict(id=uid(),media_id=mid,message=message,date=now(),read=False); self.db.execute('INSERT INTO notifications VALUES(?,?)',(x['id'],json.dumps(x,ensure_ascii=False))); self.db.commit()
    def read_notifications(self):
        for n in self.notifications():
            n['read']=True; self.db.execute('UPDATE notifications SET payload=? WHERE id=?',(json.dumps(n,ensure_ascii=False),n['id']))
        self.db.commit()
    def backup(self,destination=None):
        dst=Path(destination or self.backups/('Cineus-'+dt.date.today().isoformat()+'.zip'))
        tmp=dst.with_suffix(dst.suffix+'.tmp'); data=dict(version=1,media=self.all(),notifications=self.notifications(),settings={k:json.loads(v) for k,v in self.db.execute('SELECT key,value FROM settings') if k not in ('tmdb_key','kp_key','proxy_url','public_proxy_url')})
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('library.json',json.dumps(data,ensure_ascii=False))
            for name in {x['poster'] for x in data['media']}:
                p=self.cover(name)
                if p: z.write(p,'covers/'+p.name)
        os.replace(tmp,dst); return dst
    def auto_backup(self):
        if self.get('backup_day')==dt.date.today().isoformat(): return
        self.backup(); self.set('backup_day',dt.date.today().isoformat())
        for f in sorted(self.backups.glob('Cineus-*.zip'),reverse=True)[14:]: f.unlink(missing_ok=True)
    def restore(self,path):
        # Merge rather than erase: ID matches are replaced, other entries remain.
        with zipfile.ZipFile(path) as z:
            data=json.loads(z.read('library.json')); items=[normalize(x) for x in data['media']]
            for x in items:
                name=Path(x['poster']).name
                if name and 'covers/'+name in z.namelist():
                    if z.getinfo('covers/'+name).file_size>25_000_000: raise ValueError('Oversized cover')
                    x['poster']=self.put_cover(z.read('covers/'+name))
                else: x['poster']=''
            for x in items: self.save(x)
            for k,v in data.get('settings',{}).items():
                if k in ('collections',): self.set(k,clean_list(self.get(k,[])+v))
            for n in data.get('notifications',[]):
                if isinstance(n,dict) and n.get('id'):
                    self.db.execute('INSERT OR IGNORE INTO notifications VALUES(?,?)',(n['id'],json.dumps(n,ensure_ascii=False)))
            self.db.commit()
        return len(items)
    def export_excel(self,path):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        w=Workbook(); s=w.active; s.title='Cineus'; s.append(['ID','Type','English title','Russian title','Year','Status','Personal rating','Effective rating','Genres','Countries','Director','Cast','Tags','Collections','Notes','Watched episodes','Total episodes','Imported'])
        p=w.create_sheet('Payload'); p.append(['ID','Part','JSON']); c=w.create_sheet('Covers'); c.append(['ID','Part','Base64'])
        for x in self.all():
            a,b=progress(x); s.append([x['id'],x['kind'],x['title'],x['title_ru'],x['year'],x['status'],x['rating'],effective(x),', '.join(x['genres']),', '.join(x['countries']),', '.join(x['director']),', '.join(x['cast']),', '.join(x['tags']),', '.join(x['collections']),x['notes'][:32000],a,b,x['staged']])
            for cell in s[s.max_row]:
                if isinstance(cell.value,str): cell.data_type='s'
            raw=json.dumps(x,ensure_ascii=False)
            for i in range(0,len(raw),28000): p.append([x['id'],i//28000,raw[i:i+28000]]); p.cell(p.max_row,3).data_type='s'
            cover=self.cover(x['poster'])
            if cover:
                raw=base64.b64encode(cover.read_bytes()).decode()
                for i in range(0,len(raw),28000): c.append([x['id'],i//28000,raw[i:i+28000]])
        for cell in s[1]: cell.font=Font(color='FFFFFF',bold=True); cell.fill=PatternFill('solid',fgColor='2457B8')
        s.freeze_panes='C2'; s.auto_filter.ref=s.dimensions
        for i,col in enumerate('ABCDEFGHIJKLMNOPQR'): s.column_dimensions[col].width=32 if i in (2,3,8,10,11,14) else 18
        p.sheet_state='hidden'; c.sheet_state='hidden'; w.save(path)
    def import_excel(self,path):
        from openpyxl import load_workbook
        w=load_workbook(path,read_only=True,data_only=True)
        items=[]; images={}
        try:
            if 'Payload' in w.sheetnames:
                def pieces(sheet):
                    groups={}
                    for row in w[sheet].iter_rows(min_row=2,values_only=True):
                        i,n,value=row[:3]; groups.setdefault(str(i),[]).append((int(n),str(value or '')))
                    return {i:''.join(v for _,v in sorted(parts)) for i,parts in groups.items()}
                items=[normalize(json.loads(v)) for v in pieces('Payload').values()]
                if 'Covers' in w.sheetnames: images=pieces('Covers')
            else:
                rows=w.active.iter_rows(values_only=True); headers=[str(v or '').strip().casefold() for v in next(rows,[])]
                for values in rows:
                    d=dict(zip(headers,values)); title=d.get('title') or d.get('english title') or d.get('название')
                    if not title: continue
                    x=new_item(str(d.get('type') or 'movie')); x.update(title=str(title),year=d.get('year') or 0,rating=d.get('rating') or d.get('your rating'),status=next((k for k,v in STATUS.items() if str(d.get('status') or d.get('статус') or '').strip().casefold() in (k,v[0].casefold(),v[1].casefold())),'planned'),genres=clean_list(d.get('genres'))); items.append(normalize(x))
        finally: w.close()
        remap={x['id']:uid() for x in items}
        for x in items:
            old=x['id']; x['id']=remap[old]; x['staged']=True; x['links']=[remap[i] for i in x['links'] if i in remap]; x['poster']=self.put_cover(base64.b64decode(images[old])) if old in images else ''; self.save(x)
        return len(items)
