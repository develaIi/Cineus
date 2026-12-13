"""Opt-in per-provider public HTTP CONNECT proxy discovery; never tests with credentials."""
import ipaddress, time, random
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
import requests
from network import NetworkError
LIST='https://cdn.jsdelivr.net/gh/proxyscrape/free-proxy-list@main/proxies/protocols/http/data.txt'
ENDPOINTS={'TMDB':('https://api.themoviedb.org/3/configuration',401),'Kinopoisk':('https://kinopoiskapiunofficial.tech/api/v2.2/films/301',401),'TVmaze':('https://api.tvmaze.com/shows/1',200),'Shikimori':('https://shikimori.one/api/animes/1',200)}
def validate_proxy(value):
    try:
        u=urlsplit(value); ip=ipaddress.ip_address(u.hostname)
        return u.scheme=='http' and ip.version==4 and ip.is_global and not ip.is_multicast and not ip.is_reserved and not u.username and not u.password and 1<=u.port<=65535 and u.path in ('','/') and not u.query and not u.fragment
    except (ValueError,TypeError):return False

def candidates(text,limit=24):
    items=list(dict.fromkeys(v.strip() for v in text.splitlines() if validate_proxy(v.strip())))
    return random.sample(items,min(limit,len(items)))

def probe(proxy,provider):
    url,expected=ENDPOINTS[provider]; start=time.monotonic()
    try:
        with requests.Session() as s:
            s.trust_env=False
            with s.get(url,proxies={'https':proxy},timeout=(2.5,3),allow_redirects=False,verify=True,stream=True,headers={'User-Agent':'Cineus/2.9','Accept':'application/json'}) as r:
                if r.status_code!=expected:return None
                if 'json' not in r.headers.get('Content-Type','').lower():return None
                return round((time.monotonic()-start)*1000)
    except requests.RequestException:return None

def find_proxy(provider):
    if provider not in ENDPOINTS:raise ValueError('Unknown provider')
    try:
        with requests.Session() as s:
            with s.get(LIST,timeout=(4,6),stream=True) as r:
                r.raise_for_status(); data=bytearray()
                for chunk in r.iter_content(16384):
                    data.extend(chunk)
                    if len(data)>2_000_000:break
        pool=candidates(data.decode('ascii','ignore'))
    except requests.RequestException:raise NetworkError('ProxyScrape','connection') from None
    if not pool:return {'ok':False,'tested':0}
    with ThreadPoolExecutor(max_workers=8) as executor:
        results=list(zip(pool,executor.map(lambda p:probe(p,provider),pool)))
    valid=[(ms,p) for p,ms in results if ms is not None]
    if not valid:return {'ok':False,'tested':len(pool)}
    ms,p=min(valid);return dict(ok=True,proxy=p,provider=provider,latency=ms,tested=len(pool))
