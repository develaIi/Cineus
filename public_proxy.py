"""Opt-in per-provider public HTTP CONNECT proxy discovery; never tests with credentials."""
import ipaddress, re, time, random
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from network import NetworkError
# Multiple list sources: a single upstream goes stale or empty over time, which made
# automatic discovery "try but never find". Plain host:port lines are normalized too.
SOURCES=('https://cdn.jsdelivr.net/gh/proxyscrape/free-proxy-list@main/proxies/protocols/http/data.txt',
         'https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt',
         'https://api.proxyscrape.com/v2/?request=getproxies&protocol=http&timeout=5000&country=all&ssl=yes&anonymity=all')
LIST=SOURCES[0] # kept for backwards compatibility
ENDPOINTS={'TMDB':('https://api.themoviedb.org/3/configuration',401),'Kinopoisk':('https://kinopoiskapiunofficial.tech/api/v2.2/films/301',401),'TVmaze':('https://api.tvmaze.com/shows/1',200),'Shikimori':('https://shikimori.one/api/animes/1',200)}
HOST_PORT=re.compile(r'^(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})$')
def normalize_line(line):
    value=line.strip()
    if '://' not in value:
        m=HOST_PORT.match(value)
        if not m:return ''
        value='http://'+m.group(1)+':'+m.group(2)
    return value
def validate_proxy(value):
    try:
        u=urlsplit(value); ip=ipaddress.ip_address(u.hostname)
        return u.scheme=='http' and ip.version==4 and ip.is_global and not ip.is_multicast and not ip.is_reserved and not u.username and not u.password and 1<=u.port<=65535 and u.path in ('','/') and not u.query and not u.fragment
    except (ValueError,TypeError):return False

def candidates(text,limit=24):
    items=list(dict.fromkeys(v for v in (normalize_line(line) for line in text.splitlines()) if validate_proxy(v)))
    return random.sample(items,min(limit,len(items)))

def fetch_pool(limit=120):
    """Merge validated proxies from all reachable list sources; keep the freshest entries."""
    seen={}
    for source in SOURCES:
        try:
            with requests.Session() as s:
                with s.get(source,timeout=(4,6),stream=True) as r:
                    r.raise_for_status(); data=bytearray()
                    for chunk in r.iter_content(16384):
                        data.extend(chunk)
                        if len(data)>2_000_000:break
            for line in data.decode('ascii','ignore').splitlines():
                value=normalize_line(line)
                if validate_proxy(value):seen.setdefault(value,None)
        except (requests.RequestException,UnicodeError):continue
    if not seen:return []
    items=list(seen)
    if len(items)>limit:items=random.sample(items,limit)
    return items

def validate_probe_response(response,provider):
    expected=ENDPOINTS[provider][1]
    return response.status_code==expected and 'json' in response.headers.get('Content-Type','').lower()

def probe(proxy,provider):
    url,expected=ENDPOINTS[provider]; start=time.monotonic()
    try:
        with requests.Session() as s:
            s.trust_env=False
            with s.get(url,proxies={'https':proxy},timeout=(2.5,4),allow_redirects=False,verify=True,stream=True,headers={'User-Agent':'Cineus/2.9','Accept':'application/json'}) as r:
                if not validate_probe_response(r,provider):return None
                if provider=='TMDB':
                    with s.get('https://image.tmdb.org/t/p/w92/x.jpg',proxies={'https':proxy},timeout=(2.5,4),allow_redirects=False,stream=True,verify=True,headers={}) as img:
                        if img.status_code in (403,407) or img.status_code>=500:return None
                # A second request filters out relays that die right away.
                with s.get(url,proxies={'https':proxy},timeout=(2.5,4),allow_redirects=False,stream=True,verify=True,headers={}) as again:
                    if not validate_probe_response(again,provider):return None
                return round((time.monotonic()-start)*1000)
    except requests.RequestException:return None

def find_proxy(provider):
    if provider not in ENDPOINTS:raise ValueError('Unknown provider')
    pool=fetch_pool()
    if not pool:raise NetworkError('ProxyScrape','connection')
    valid=[]
    executor=ThreadPoolExecutor(max_workers=16)
    try:
        futures={executor.submit(probe,p,provider):p for p in pool}
        for future in as_completed(futures):
            ms=future.result()
            if ms is not None:valid.append((ms,futures[future]))
            # Stop early once several working relays were measured; enough to pick the fastest.
            if len(valid)>=3:break
    finally:executor.shutdown(wait=False,cancel_futures=True)
    tested=len(pool) if not valid else min(len(pool),sum(1 for f in futures if f.done()))
    if not valid:return {'ok':False,'tested':tested}
    ms=min(valid)[0];p=min(valid)[1];return dict(ok=True,proxy=p,chain=','.join(v for _,v in sorted(valid)[:3]),provider=provider,latency=ms,tested=tested)
