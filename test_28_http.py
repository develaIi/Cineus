"""Exercise the full launch/close pipeline with a simulated browser child over real HTTP."""
import os,sys,subprocess,tempfile
from pathlib import Path
from core import Store,new_item

def main():
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); root=d/'data'; s=Store(root);x=new_item('movie');x.update(title='Local movie',title_ru='Local movie',rating=8);s.save(x);s.set('auto_updates',False);s.db.close()
        bin=d/'bin';bin.mkdir();wrapper=bin/'google-chrome'
        wrapper.write_text('#!'+sys.executable+'\n'+'''import sys,urllib.request,json,re,time
url=next(x.split('=',1)[1] for x in sys.argv if x.startswith('--app='))
html=urllib.request.urlopen(url,timeout=3).read().decode();token=re.search(r'name="cineus-token" content="([^"]+)"',html)[1]
assert 'name="cineus-external" content="1"' in html
assert 'name="cineus-safe" content="0"' in html
assert urllib.request.urlopen(url+'favicon.ico').status==200
assert urllib.request.urlopen(url+'app.js').status==200
def call(action,payload={}):
    req=urllib.request.Request(url+'api',data=json.dumps(dict(action=action,payload=payload)).encode(),headers={'X-Cineus-Token':token,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=3) as r:return json.loads(r.read())
state=call('state')['data'];assert state['items'][0]['title']=='Local movie';assert state['items'][0]['rating']==8
assert call('heartbeat')['ok'];time.sleep(.6)
mode=__import__('os').environ.get('TEST_EXIT')
if mode=='1':assert call('exit_external')['ok']
if mode=='2':
    page=re.search(r'name="cineus-page" content="([^"]+)"',html)[1]
    html2=urllib.request.urlopen(url,timeout=3).read().decode();newpage=re.search(r'name="cineus-page" content="([^"]+)"',html2)[1]
    assert newpage!=page
    assert call('page_closed',{'page':page})['ok'];time.sleep(6)
    assert call('heartbeat',{'page':newpage})['ok']
    assert call('page_closed',{'page':newpage})['ok']
    time.sleep(20) # watchdog should close this child before it naturally exits

''');wrapper.chmod(0o755)
        env=dict(os.environ,CINEUS_DATA_DIR=str(root),PATH=str(bin)+os.pathsep+os.environ['PATH'])
        for explicit in ('2',):
            r=subprocess.run([sys.executable,'cineus.py'],env=dict(env,TEST_EXIT=explicit),timeout=24,check=True)
            log=(root/'runtime.log').read_text();assert 'Standalone renderer ready' in log;assert 'Cineus exited' in log;assert 'Browser renderer selected' not in log
            assert not list((root/'renderer-sessions').iterdir());assert 'Browser page closed; stopping Cineus' in log
        s=Store(root,initialize=False);assert s.all()[0]['rating']==8;s.db.close()
        print('Actual local HTTP: stale page close ignored; current page close stops server and browser; database preserved')
if __name__=='__main__':main()
