"""Bounded network requests, explicit proxy choice and credential-free errors."""
import requests, re, threading, time
from urllib.parse import urlsplit, urljoin

class NetworkError(ValueError):
    def __init__(self, provider, code, lang='ru'):
        self.provider, self.code = provider, code
        msgs={
            'missing':('Укажите ключ в настройках.','Enter an API key in Settings.'),
            'auth':('Ключ не принят сервером (401). Проверьте его.','API key rejected (401). Check your key.'),
            'forbidden':('Сервер отклонил доступ (403). Возможны ограничения доступа.','Access denied (403). Access restrictions are possible.'),
            'connection':('Не удалось подключиться. Проверьте интернет, региональные ограничения или прокси.','Connection failed. Check internet, regional restrictions or proxy.'),
            'timeout':('Сервер не ответил вовремя. Повторите позже.','Server timed out. Try again later.'),
            'proxy':('Прокси недоступен или требует авторизацию. Проверьте настройки.','Proxy unavailable or authentication required. Check settings.'),
            'tls':('Не удалось проверить защищённое соединение. Проверьте сертификаты и часы ПК.','Secure connection verification failed. Check certificates and system clock.'),
            'quota':('Лимит запросов исчерпан. Попробуйте позже.','Request limit reached. Try later.'),
            'server':('Сервис временно недоступен.','Service temporarily unavailable.'),
            'notfound':('Запись не найдена.','Record not found.'),
            'response':('Неожиданный ответ сервера.','Unexpected server response.'),
            'retired':('Источник отключён. Используйте Shikimori.','Provider retired. Use Shikimori.'),
            'config':('Укажите корректный HTTP/HTTPS-прокси (например http://127.0.0.1:8080).','Enter a valid HTTP/HTTPS proxy (e.g. http://127.0.0.1:8080).'),
        }
        super().__init__(provider+': '+msgs.get(code,msgs['response'])[lang!='ru'])

HOSTS={'TMDB':'https://api.themoviedb.org/3','Kinopoisk':'https://kinopoiskapiunofficial.tech/api','TVmaze':'https://api.tvmaze.com','Shikimori':'https://shikimori.one/api'}
POSTER_HOSTS={'image.tmdb.org','content.tmdb.com','cdn.myanimelist.net','cdn.myanimelist.net.cn','kinopoiskapiunofficial.tech','www.kinopoiskapiunofficial.tech','st.kp.yandex.net','avatars.mds.yandex.net','avatar.mds.yandex.net','static.tvmaze.com','shikimori.one','shikimori.io','desu.shikimori.one','desu.shikimori.io','nyaa.shikimori.one','nyaa.shikimori.io','kawai.shikimori.one','kawai.shikimori.io','camo-v3.shikimori.one','camo-v3.shikimori.io','shiki.one','desu.shiki.one','nyaa.shiki.one','kawai.shiki.one'}
TMDB_SIZES=('w500','w780','w342','original')
IMAGE_LIMIT=threading.BoundedSemaphore(4)

def tmdb_variants(url):
    # TMDB serves posters under several size prefixes; if one is missing (404),
    # fall back to the others instead of dropping the cover entirely.
    m=re.match(r'^(https://image\.tmdb\.org/t/p/)(w500|w780|w342|original)(/.+)$',url or '')
    if not m:return [url]
    base,path=m.group(1),m.group(3)
    return [base+size+path for size in TMDB_SIZES if base+size+path!=url]+[url]

def valid_poster(url):
    try:
        u=urlsplit(url); return u.scheme=='https' and u.hostname in POSTER_HOSTS and not u.username and not u.password and u.port in (None,443)
    except (ValueError,TypeError):return False

class Network:
    def __init__(self,mode='system',proxy='',lang='ru',public_proxy='',public_provider=''):
        self.mode,self.proxy,self.lang=mode,str(proxy).strip(),lang
        self.public_proxy,self.public_provider=public_proxy,public_provider
    def proxies_for(self,provider):
        if provider and provider==self.public_provider and self.public_proxy:return self.public_proxy.split(',')
        return [None]
    def session(self,provider=None,relay=None):
        s=requests.Session(); s.trust_env=self.mode=='system'
        if provider and provider==self.public_provider and self.public_proxy:
            from public_proxy import validate_proxy
            relay=relay or self.public_proxy.split(',')[0]
            if not validate_proxy(relay):
                s.close(); raise NetworkError('Proxy','config',self.lang)
            s.trust_env=False; s.proxies={'https':relay}; return s
        if self.mode=='custom':
            try:
                u=urlsplit(self.proxy); assert u.scheme in ('http','https') and u.hostname and u.port and u.path in ('','/') and not u.query and not u.fragment
            except (ValueError,AssertionError):
                s.close(); raise NetworkError('Proxy','config',self.lang) from None
            s.proxies={'http':self.proxy,'https':self.proxy}
        return s
    def request(self,provider,path,params=None,headers=None):
        relays=self.proxies_for(provider)
        for i,relay in enumerate(relays):
            try:return self._request(provider,path,params,headers,relay)
            except NetworkError as e:
                if i==len(relays)-1 or e.code not in ('proxy','timeout','connection','tls'):raise
    def _request(self,provider,path,params,headers,relay):
        try:
            with self.session(provider,relay) as s:
                with s.get(HOSTS[provider]+path,params=params,headers=headers,timeout=(4,10),allow_redirects=False) as r:
                    code=r.status_code
                    if provider=='Shikimori' and code in (301,302,307,308):
                        u=urlsplit(r.headers.get('Location',''))
                        if u.scheme=='https' and u.hostname in ('shikimori.one','shikimori.io') and u.path=='/api'+path and not u.username and not u.password and u.port in (None,443):
                            with s.get('https://'+u.hostname+u.path,params=params,headers=headers,timeout=(4,10),allow_redirects=False) as moved:
                                if moved.status_code==200:
                                    try:return moved.json()
                                    except ValueError:raise NetworkError(provider,'response',self.lang) from None
                                code=moved.status_code
                    if code!=200:
                        err={401:'auth',403:'forbidden',404:'notfound',407:'proxy',429:'quota',402:'quota'}.get(code,'server' if code>=500 else 'response')
                        raise NetworkError(provider,err,self.lang)
                    try:return r.json()
                    except ValueError:raise NetworkError(provider,'response',self.lang) from None
        except requests.exceptions.ProxyError: raise NetworkError(provider,'proxy',self.lang) from None
        except requests.exceptions.SSLError: raise NetworkError(provider,'tls',self.lang) from None
        except requests.exceptions.Timeout: raise NetworkError(provider,'timeout',self.lang) from None
        except requests.exceptions.ConnectionError: raise NetworkError(provider,'connection',self.lang) from None
        except requests.RequestException: raise NetworkError(provider,'response',self.lang) from None
    def shiki_poster(self,anime_id):
        # Fixed endpoint and read-only query; no API credentials are forwarded.
        if not re.fullmatch(r'[0-9]{1,10}',str(anime_id)):return {}
        query='query($ids: String) { animes(ids: $ids, limit: 1) { id malId poster { originalUrl mainUrl } } }'
        try:
            with self.session('Shikimori') as s:
                for host in ('shikimori.io','shikimori.one'):
                    with s.post('https://'+host+'/api/graphql',json={'query':query,'variables':{'ids':str(anime_id)}},headers={'User-Agent':'Cineus/2.9 (personal desktop library)','Accept':'application/json'},timeout=(4,8),allow_redirects=False) as r:
                        if r.status_code!=200:continue
                        rows=(r.json().get('data') or {}).get('animes') or []
                        return next((x for x in rows if str(x.get('id'))==str(anime_id)),{})
        except (requests.RequestException,NetworkError,ValueError,TypeError,AttributeError):pass
        return {}
    def fetch_image(self,url):
        # TMDB images must use the same relay as the TMDB API.
        host=urlsplit(url).hostname if valid_poster(url) else ''
        relays=self.proxies_for('TMDB') if host in ('image.tmdb.org','content.tmdb.com') else [None]
        data=b''
        for relay in relays+([None] if relays!=[None] else []):
            data=self._fetch_image(url,'TMDB' if relay else None,relay)
            if data:break
        return data
    def _fetch_image(self,url,provider,relay):
        # One image fetch; returns None on retryable HTTP failures (missing size, 429, 5xx).
        if not valid_poster(url):return b''
        try:
            with IMAGE_LIMIT, self.session(provider,relay) as s:
                for _ in range(4):
                    if not valid_poster(url):return b''
                    headers={'User-Agent':'Cineus/2.9 (personal desktop library)','Accept':'image/avif,image/webp,image/png,image/jpeg,image/*'}
                    if 'shiki' in urlsplit(url).hostname:headers['Referer']='https://shikimori.one/'
                    with s.get(url,headers=headers,timeout=(4,8),stream=True,allow_redirects=False) as r:
                        if r.status_code in (301,302,303,307,308):
                            location=r.headers.get('Location','')
                            if not location:return b''
                            url=urljoin(url,location); continue
                        if r.status_code in (429,500,502,503,504):return None
                        if r.status_code!=200 or not r.headers.get('Content-Type','').lower().startswith(('image/','application/octet-stream')):return b''
                        out=bytearray(); started=time.monotonic()
                        for chunk in r.iter_content(65536):
                            out.extend(chunk)
                            if len(out)>8_000_000 or time.monotonic()-started>15:return b''
                        return bytes(out)
        except (requests.RequestException,NetworkError,ValueError):return b''
        return b''
    def download(self,url):
        data=self.fetch_image(url)
        if data is None or (not data and url in tmdb_variants(url)):
            # TMDB covers occasionally miss a single size prefix or throttle one attempt:
            # retry across the known sizes instead of dropping the poster.
            for variant in tmdb_variants(url):
                if variant==url:continue
                got=self.fetch_image(variant)
                if got:return got
        return data or b''

def redact(message,*secrets):
    # Never emit raw network URLs, tokens or proxy authentication strings.
    for value in secrets:
        if value: message=message.replace(str(value),'[hidden]')
    message=re.sub(r'(?i)https?://[^\s\'"<>]+','[URL]',message)
    message=re.sub(r'(?i)(api_key|x-api-key|authorization|bearer)\s*[:= ]\s*[^\s&,;]+',r'\1=[hidden]',message)
    return message[:500]
