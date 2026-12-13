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
if __import__('os').environ.get('TEST_EXIT')=='1':assert call('exit_external')['ok']
''');wrapper.chmod(0o755)
        env=dict(os.environ,CINEUS_DATA_DIR=str(root),PATH=str(bin)+os.pathsep+os.environ['PATH'])
        for explicit in ('0','1'):
            r=subprocess.run([sys.executable,'cineus.py'],env=dict(env,TEST_EXIT=explicit),timeout=15,check=True)
            log=(root/'runtime.log').read_text();assert 'Standalone renderer ready' in log;assert 'Cineus exited' in log;assert 'Browser renderer selected' not in log
            assert not list((root/'renderer-sessions').iterdir())
        s=Store(root,initialize=False);assert s.all()[0]['rating']==8;s.db.close()
        print('Actual local HTTP: app launch, read library, heartbeat, child exit, explicit exit, relaunch and database preservation passed')
if __name__=='__main__':main()
