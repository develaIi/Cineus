"""Optional online metadata. No account data or AI is sent to any provider."""
from __future__ import annotations
import requests, time, threading, datetime as dt
from core import new_item, ep, identity
from genre_catalog import canonical_genres, provider_genres
from network import Network, NetworkError, valid_poster, tmdb_variants
from html import unescape
from urllib.parse import urljoin
import re
import io
from PIL import Image

class Online:
    lock=threading.Lock(); last=0
    shiki_lock=threading.Lock(); shiki_last=0
    def __init__(self,key='',kp_key='',mode='system',proxy='',lang='ru',preferred='auto',public_proxy='',public_provider=''):
        self.key=key.strip(); self.kp_key=kp_key.strip(); self.lang=lang; self.preferred=preferred
        self.net=Network(mode,proxy,lang,public_proxy,public_provider)
    def tm(self,path,**params):
        if not self.key: raise NetworkError('TMDB','missing',self.lang)
        headers={}; params=dict(params)
        if len(self.key)>40: headers['Authorization']='Bearer '+self.key
        else: params['api_key']=self.key
        return self.net.request('TMDB',path,params,headers)
    def shiki(self,path,**params):
        with Online.shiki_lock:
            time.sleep(max(0,0.5-(time.monotonic()-Online.shiki_last)))
            Online.shiki_last=time.monotonic()
            return self.net.request('Shikimori',path,params,{'User-Agent':'Cineus/2.9 (personal desktop library)','Accept':'application/json'})
    def kp(self,path,**params):
        if not self.kp_key: raise NetworkError('Kinopoisk','missing',self.lang)
        return self.net.request('Kinopoisk',path,params,{'X-API-KEY':self.kp_key})
    def maze(self,path,**params):return self.net.request('TVmaze',path,params)
    @staticmethod
    def img(path): return 'https://image.tmdb.org/t/p/w500'+path if path else ''
    def download(self,url):return self.net.download(url)
    @staticmethod
    def shiki_urls(d):
        image=d.get('image') or {}; poster=d.get('poster') or {}
        urls=[poster.get('originalUrl'),poster.get('mainUrl'),image.get('original'),image.get('preview'),image.get('x96'),image.get('x48')]
        return list(dict.fromkeys(u for raw in urls if isinstance(raw,str) and raw for u in [urljoin('https://shikimori.one/',raw)] if valid_poster(u)))
    def tmdb_api_images(self,source,source_id):
        # Last-resort fallback: ask the TMDB API for alternative images of this title.
        if source not in ('tmdb_movie','tmdb_tv') or not re.fullmatch(r'[0-9]{1,10}',str(source_id or '')):return []
        try:
            d=self.tm('/'+('movie' if source=='tmdb_movie' else 'tv')+'/'+str(source_id),append_to_response='images')
        except (NetworkError,ValueError):return []
        paths=[i.get('file_path') for i in (d.get('images',{}) or {}).get('posters',[]) if isinstance(i,dict) and i.get('file_path')]
        paths.append(d.get('poster_path'))
        return list(dict.fromkeys(self.img(p) for p in paths if p))
    def cover_data(self,x):
        # Check actual image bytes before accepting a candidate, including fallback.
        seen=set()
        def attempt(url):
            if not valid_poster(url) or url in seen:return b'', ''
            seen.add(url); data=self.download(url)
            if data:
                try:
                    with Image.open(io.BytesIO(data)) as im:
                        if im.width*im.height>20_000_000:return b'', ''
                        im.verify()
                    return data,url
                except (OSError,ValueError,Image.DecompressionBombError):pass
            return b'', ''
        data,url=attempt(x.get('poster_url',''))
        if data:return data,url
        for variant in tmdb_variants(x.get('poster_url','')) if valid_poster(x.get('poster_url','')) else []:
            data,url=attempt(variant)
            if data:return data,url
        if str(x.get('source','')).startswith('tmdb_'):
            for candidate in self.tmdb_api_images(x.get('source'),x.get('source_id')):
                data,url=attempt(candidate)
                if data:return data,url
        if x.get('source')=='jikan':
            try:x=self.legacy_anime(x)
            except NetworkError:return b'', ''
        if x.get('source')!='shiki':return data,url
        anime_id=str(x.get('source_id',''))
        if not re.fullmatch(r'[0-9]{1,10}',anime_id):return b'', ''
        with Online.shiki_lock:
            time.sleep(max(0,0.5-(time.monotonic()-Online.shiki_last)))
            Online.shiki_last=time.monotonic()
            row=self.net.shiki_poster(anime_id)
        for candidate in self.shiki_urls(row):
            data,url=attempt(candidate)
            if data:return data,url
        return b'', ''
    def diagnostics(self,provider):
        if provider=='TMDB': self.tm('/configuration')
        elif provider=='Kinopoisk': self.kp('/v2.2/films/301')
        elif provider=='TVmaze': self.maze('/shows/1')
        elif provider=='Jikan': raise NetworkError('Jikan','retired',self.lang)
        elif provider=='Shikimori': self.shiki('/animes/1')
        else: raise ValueError('Unknown provider')
        return True
    def tm_summary(self,d,kind,lang='en-US'):
        x=new_item(kind); title=d.get('title') or d.get('name') or ''; original=d.get('original_title') or d.get('original_name') or title
        x.update(title=title if lang=='en-US' else original,title_ru=title if lang=='ru-RU' else '',original_title=original,year=int((d.get('release_date') or d.get('first_air_date') or '0000')[:4] or 0),poster_url=self.img(d.get('poster_path')),description=d.get('overview') or '',source='tmdb_'+kind,source_id=str(d['id']),public_score=d.get('vote_average') or 0)
        return x
    def ji_summary(self,d):
        x=new_item('anime'); title=d.get('title_english') or d.get('title') or ''; orig=d.get('title_japanese') or d.get('title') or title
        x.update(title=title,original_title=orig,year=d.get('year') or int((d.get('aired',{}).get('from') or '0000')[:4]),poster_url=(d.get('images',{}).get('jpg',{}).get('large_image_url') or ''),description=d.get('synopsis') or '',genres=provider_genres((d.get('genres') or [])+(d.get('themes') or [])+(d.get('demographics') or [])+(d.get('explicit_genres') or [])),countries=['JP'],source='jikan',source_id=str(d['mal_id']),public_score=d.get('score') or 0)
        return x
    def search(self,query,kind,lang='ru',preferred=None):
        return self.search_info(query,kind,lang,preferred)['items']
    def search_info(self,query,kind,lang='ru',preferred=None):
        preferred=preferred or self.preferred
        if kind=='anime':
            order=['Shikimori']
        elif preferred=='tmdb': order=['TMDB']
        elif preferred=='kp': order=['Kinopoisk']
        elif preferred=='maze' and kind=='tv': order=['TVmaze']
        elif preferred=='maze': raise ValueError('TVmaze: '+('только сериалы. Выберите другой источник для фильмов.' if lang=='ru' else 'TV shows only. Select another provider for movies.'))
        else: order=['TMDB','Kinopoisk']+(['TVmaze'] if kind=='tv' else [])
        errors=[]; successes=[]
        for provider in order:
            try:
                if provider=='Shikimori': items=[self.shiki_summary(d) for d in self.shiki('/animes',search=query,limit=15,censored='true')]
                elif provider=='TMDB':
                    locale='ru-RU' if lang=='ru' else 'en-US'; path='/search/'+('movie' if kind=='movie' else 'tv')
                    items=[self.tm_summary(d,kind,locale) for d in self.tm(path,query=query,language=locale,include_adult='false').get('results',[])[:20]]
                elif provider=='Kinopoisk':
                    data=self.kp('/v2.1/films/search-by-keyword',keyword=query,page=1).get('films',[])
                    items=[self.kp_summary(d,kind) for d in data if (d.get('type') in ('TV_SERIES','MINI_SERIES','TV_SHOW'))==(kind=='tv') and d.get('filmId')][:20]
                else:items=[self.maze_summary(d['show']) for d in self.maze('/search/shows',q=query)[:20]]
                successes.append(provider)
                if items:return dict(items=items,provider=provider,warnings=errors)
            except NetworkError as e: errors.append(str(e))
        if not successes:raise ValueError('\n'.join(errors))
        return dict(items=[],provider=', '.join(successes),warnings=errors)
    def alternatives(self,item):
        kind=item.get('kind','movie'); year=int(item.get('year') or 0); out=[]; errors=[]
        query=item.get('original_title') or item.get('title') or item.get('title_ru')
        if not query:raise ValueError('Укажите название / Enter a title')
        kinds=['tv','movie'] if kind=='anime' else [kind]
        sources=(['Shikimori'] if kind=='anime' else [])+['TMDB','Kinopoisk']+(['TVmaze'] if kind!='movie' else [])
        for name in sources:
            try:
                for k in (['anime'] if name=='Shikimori' else ['tv'] if name=='TVmaze' else kinds):
                    found=self.search_info(query,k,'en',{'TMDB':'tmdb','Kinopoisk':'kp','TVmaze':'maze'}.get(name))['items']
                    found=[z for z in found if not year or not z['year'] or abs(z['year']-year)<=1][:3]
                    for z in found:
                        posters=[z['poster_url']]
                        if name=='TMDB':
                            path='/'+k+'/'+z['source_id']
                            ru=self.tm(path,language='ru-RU')
                            z.update(title_ru=ru.get('title') or ru.get('name') or '',description_ru=ru.get('overview') or '')
                            images=self.tm(path+'/images',include_image_language='ru,en,null')
                            posters+=[self.img(i['file_path']) for i in images.get('posters',[])[:8]]
                        elif name!='TVmaze':z=self.details(z,False)
                        posters.append(z.get('poster_url'))
                        row={f:z.get(f) for f in ('title','title_ru','year','description','description_ru','genres')}
                        row.update(provider=name,posters=[u for u in dict.fromkeys(posters) if u and valid_poster(u)])
                        out.append(row)
            except (NetworkError,ValueError,KeyError) as e:errors.append(name+': '+str(e))
        return dict(items=out,errors=errors)
    def kp_summary(self,d,kind):
        x=new_item(kind); ru=d.get('nameRu') or ''; en=d.get('nameEn') or d.get('nameOriginal') or ''
        country={'сша':'US','канада':'CA','россия':'RU','ссср':'SU','великобритания':'GB','франция':'FR','германия':'DE','италия':'IT','испания':'ES','япония':'JP','китай':'CN','южная корея':'KR','корея южная':'KR','австралия':'AU','индия':'IN','украина':'UA','беларусь':'BY','польша':'PL','литва':'LT','швеция':'SE','норвегия':'NO','дания':'DK','финляндия':'FI','чехия':'CZ','нидерланды':'NL','бельгия':'BE','австрия':'AT','швейцария':'CH','ирландия':'IE','португалия':'PT','греция':'GR','венгрия':'HU','румыния':'RO','турция':'TR'}
        gs=provider_genres(d.get('genres')); cs=[c.get('country','') for c in d.get('countries',[])]
        try:year=int(d.get('year') or 0)
        except (ValueError,TypeError):year=0
        x.update(title=en or ru,title_ru=ru,original_title=d.get('nameOriginal') or en,year=year,poster_url=d.get('posterUrlPreview') or d.get('posterUrl') or '',genres=gs,countries=[country.get(c.casefold(),c) for c in cs if c],description_ru=d.get('description') or '',source='kp_'+kind,source_id=str(d.get('kinopoiskId') or d.get('filmId')),public_score=d.get('ratingKinopoisk') or d.get('rating') or 0,imdb_id=d.get('imdbId') or '',source_url=d.get('webUrl') or '')
        return x
    def kp_details(self,x,episodes=True):
        id=x['source_id']; kind=x['kind']; path='/v2.2/films/'+id; d=self.kp(path); kind='tv' if d.get('type') in ('TV_SERIES','MINI_SERIES','TV_SHOW') else 'movie'; a=self.kp_summary(d,kind)
        a['runtime']=d.get('filmLength') or 0
        if episodes:
            try:
                staff=self.kp('/v1/staff',filmId=id)
                a['cast']=[z.get('nameEn') or z.get('nameRu') for z in staff if z.get('professionKey')=='ACTOR' and (z.get('nameEn') or z.get('nameRu'))][:25]
                a['director']=[z.get('nameEn') or z.get('nameRu') for z in staff if z.get('professionKey')=='DIRECTOR' and (z.get('nameEn') or z.get('nameRu'))]
                a['person_aliases']={k:{z.get('nameEn') or z.get('nameRu'):[v for v in (z.get('nameEn'),z.get('nameRu')) if v] for z in staff if z.get('professionKey')==role and (z.get('nameEn') or z.get('nameRu'))} for k,role in [('cast','ACTOR'),('director','DIRECTOR')]}
            except NetworkError:pass
        if kind=='tv':
            for s in self.kp(path+'/seasons').get('items',[]):
                es=[ep(e['episodeNumber'],e.get('nameEn'),e.get('nameRu'),e.get('releaseDate') or '') for e in s.get('episodes',[]) if e.get('episodeNumber')]
                a['seasons'].append(dict(number=s['number'],title='',episodes=es))
        a['release']=self.release_info(a['seasons']); return a
    @staticmethod
    def release_info(seasons):
        now=dt.date.today().isoformat(); es=[(s['number'],e) for s in seasons for e in s['episodes']]; dated=[(n,e) for n,e in es if e.get('air_date')]; past=sorted([(e['air_date'],n,e['number']) for n,e in dated if e['air_date']<=now]); future=sorted(e['air_date'] for n,e in dated if e['air_date']>now)
        return dict(next=future[0] if future else '',last=past[-1][0] if past else '',last_number=f'{past[-1][1]}:{past[-1][2]}' if past else '',count=len(es),seasons=len(seasons))
    def maze_summary(self,d):
        x=new_item('tv'); network=d.get('network') or d.get('webChannel') or {}; country=(network.get('country') or {}).get('code'); 
        x.update(title=d.get('name') or '',original_title=d.get('name') or '',year=int((d.get('premiered') or '0000')[:4]),poster_url=(d.get('image') or {}).get('medium') or '',description=unescape(re.sub('<[^>]+>','',d.get('summary') or '')),genres=canonical_genres(d.get('genres')),countries=[country] if country else [],source='tvmaze',source_id=str(d['id']),public_score=(d.get('rating') or {}).get('average') or 0,runtime=d.get('averageRuntime') or d.get('runtime') or 0,imdb_id=(d.get('externals') or {}).get('imdb') or '',source_url=d.get('url') or '')
        return x
    def maze_details(self,x,episodes=True):
        path='/shows/'+x['source_id']; a=self.maze_summary(self.maze(path)); by={}
        for e in self.maze(path+'/episodes'):
            if e.get('number') and e.get('season') is not None:by.setdefault(e['season'],[]).append(ep(e['number'],e.get('name'),air_date=e.get('airdate') or '',runtime=e.get('runtime')))
        a['seasons']=[dict(number=n,title='',episodes=es) for n,es in sorted(by.items())]; a['release']=self.release_info(a['seasons'])
        if episodes:
            for suffix,key in [('cast','cast'),('crew','director')]:
                try:a[key]=list(dict.fromkeys(z['person']['name'] for z in self.maze(path+'/'+suffix) if key=='cast' or z.get('type') in ('Creator','Director')))[:25]
                except NetworkError:pass
            try:a['title_ru']=next((z['name'] for z in self.maze(path+'/akas') if (z.get('country') or {}).get('code')=='RU'),'')
            except NetworkError:pass
        return a
    def details(self,x,episodes=True):
        if x['source']=='shiki': return self.shiki_details(x,episodes)
        if x['source']=='jikan': return self.shiki_details(self.legacy_anime(x),episodes)
        if x['source'].startswith('kp_'): return self.kp_details(x,episodes)
        if x['source']=='tvmaze': return self.maze_details(x,episodes)
        kind=x['kind']; path='/'+('movie' if kind=='movie' else 'tv')+'/'+str(x['source_id'])
        d=self.tm(path,language='en-US',append_to_response='credits,external_ids'); ru=self.tm(path,language='ru-RU'); a=self.tm_summary(d,kind)
        a['imdb_id']=(d.get('external_ids') or {}).get('imdb_id') or d.get('imdb_id') or ''
        a['title_ru']=ru.get('title') or ru.get('name') or ''; a['description_ru']=ru.get('overview') or ''
        a['genres']=provider_genres(d.get('genres')); a['countries']=[g['iso_3166_1'] for g in d.get('production_countries',[])] or d.get('origin_country',[])
        credits=d.get('credits',{}); a['cast']=[c['name'] for c in credits.get('cast',[])[:25]]; a['director']=list(dict.fromkeys([c['name'] for c in credits.get('crew',[]) if c.get('job')=='Director']+[c['name'] for c in d.get('created_by',[])]))
        a['runtime']=d.get('runtime') or next(iter(d.get('episode_run_time') or []),0); a['collection_id']=(d.get('belongs_to_collection') or {}).get('id')
        next_ep=d.get('next_episode_to_air') or {}; last=d.get('last_episode_to_air') or {}
        a['release']=dict(next=next_ep.get('air_date') or (d.get('release_date') if kind=='movie' else '') or '',last=last.get('air_date') or '',last_number=f"{last.get('season_number',0)}:{last.get('episode_number',0)}",count=d.get('number_of_episodes') or 0,seasons=d.get('number_of_seasons') or 0,status=d.get('status') or '')
        if kind=='tv':
            for s in d.get('seasons',[]):
                n=s.get('season_number',0)
                if n==0: continue
                es=[ep(i) for i in range(1,(s.get('episode_count') or 0)+1)]
                if episodes:
                    try:
                        sd=self.tm(path+'/season/'+str(n),language='en-US'); es=[ep(e['episode_number'],e.get('name'),air_date=e.get('air_date'),runtime=e.get('runtime')) for e in sd.get('episodes',[])] or es
                    except (requests.RequestException,NetworkError): pass
                a['seasons'].append(dict(number=n,title=s.get('name') or '',episodes=es))
        return a
    def legacy_anime(self,x):
        # Do not silently assume equality of two providers' IDs.
        row=self.net.shiki_poster(str(x['source_id']))
        if str(row.get('malId') or '')!=str(x['source_id']):
            raise NetworkError('Shikimori','notfound',self.lang)
        return dict(x,source='shiki',source_id=str(row['id']))
    @staticmethod
    def shiki_relation(value):
        return {'Sequel':'Sequel','Prequel':'Prequel','Продолжение':'Sequel','Предыстория':'Prequel'}.get(value,value or '')
    def shiki_summary(self,d):
        x=new_item('anime'); title=d.get('name') or d.get('russian') or ''; urls=self.shiki_urls(d); url=urls[0] if urls else ''
        try: public=float(d.get('score') or 0)
        except (ValueError,TypeError): public=0
        x.update(title=title,title_ru=d.get('russian') or '',original_title=(d.get('japanese') or [title])[0] if isinstance(d.get('japanese'),list) else d.get('japanese') or title,year=int((d.get('aired_on') or '0000')[:4]),poster_url=url if valid_poster(url) else '',description_ru=unescape(re.sub(r'<[^>]+>','',d.get('description_html') or d.get('description') or '')),genres=provider_genres(d.get('genres')),countries=['JP'],source='shiki',source_id=str(d['id']),public_score=public)
        return x
    def shiki_details(self,x,episodes=True):
        path='/animes/'+x['source_id']; d=self.shiki(path); a=self.shiki_summary(d)
        a['title']=next((v for v in (d.get('english') or []) if v),a['title']) if isinstance(d.get('english'),list) else d.get('english') or a['title']
        a['runtime']=d.get('duration') or 0; count=max(d.get('episodes') or 0,d.get('episodes_aired') or 0)
        a['seasons']=[dict(number=1,title='',episodes=[ep(i,runtime=a['runtime']) for i in range(1,count+1)])]
        a['relations']=x.get('relations',[])
        try:
            a['relations']=[dict(source='shiki',source_id=str(r['anime']['id']),title=r['anime'].get('russian') or r['anime'].get('name') or '',relation=self.shiki_relation(r.get('relation'))) for r in self.shiki(path+'/related') if r.get('anime')]
        except NetworkError:
            if not episodes: raise
        a['release']=dict(next=(d.get('next_episode_at') or (d.get('aired_on') if d.get('status')=='anons' else '') or '')[:10],last=d.get('released_on') or '',count=count, aired_count=d.get('episodes_aired') or 0,seasons=1,status=d.get('status') or '',sequel_ids=sorted(r['source_id'] for r in a['relations'] if r['relation']=='Sequel'))
        return a
    def related(self,x,continuations=False):
        if x['source']=='shiki':
            if continuations:
                return [dict(self.shiki_summary(r['anime']),relation=self.shiki_relation(r.get('relation'))) for r in self.shiki('/animes/'+x['source_id']+'/related') if r.get('anime')]
            return [self.shiki_summary(d) for d in self.shiki('/animes/'+x['source_id']+'/similar')[:20]]
        if x['source']=='jikan': return self.related(self.legacy_anime(x),continuations)
        if x['source'].startswith('kp_'):
            kind=x['kind']; id=x['source_id']
            if continuations:
                path='/v2.1/films/'+id+'/sequels_and_prequels'
                data=self.kp(path); data=data if isinstance(data,list) else data.get('items',[])
            else: data=self.kp('/v2.2/films/'+id+'/similars').get('items',[])
            return [dict(self.kp_summary(d,kind),relation=d.get('relationType') or '') for d in data if (d.get('filmId') or d.get('kinopoiskId')) and str(d.get('filmId') or d.get('kinopoiskId'))!=id]
        if not x['source'].startswith('tmdb_'): return []
        kind=x['kind']; id=x['source_id']; path='/'+('movie' if kind=='movie' else 'tv')+'/'+id
        if continuations:
            if kind!='movie': return []
            cid=x.get('collection_id') or self.details(x,False).get('collection_id')
            if not cid: return []
            return [self.tm_summary(d,'movie') for d in self.tm('/collection/'+str(cid),language='en-US').get('parts',[]) if str(d['id'])!=id]
        d=self.tm(path+'/recommendations',language='en-US'); return [self.tm_summary(z,kind) for z in d.get('results',[])[:20]]
    def recommendations(self,items):
        from core import effective
        seeds=sorted([x for x in items if identity(x) and effective(x) is not None and x['status'] in ('watched','watching')],key=lambda x:effective(x),reverse=True)[:6]
        existing={identity(x) for x in items if identity(x)}; scores={}; result={}; errors=[]
        for seed in seeds:
            try:
                for pos,x in enumerate(self.related(seed)):
                    k=identity(x)
                    if k in existing: continue
                    scores[k]=scores.get(k,0)+effective(seed)*(1-pos/30); result[k]=x
            except NetworkError as e: errors.append(str(e))
        if not result and errors: raise ValueError(errors[0])
        return [result[k] for k in sorted(scores,key=scores.get,reverse=True)][:40]
