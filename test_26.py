import io,json,tempfile,threading,unittest,urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from PIL import Image
import cineus
from core import Store,new_item,ep

class Stability(unittest.TestCase):
    def test_slow_provider_does_not_block_local_state_or_thumbnail(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); s=Store(root); x=new_item('anime'); x.update(title='Local anime',source='shiki',source_id='42',status='waiting'); b=io.BytesIO(); Image.new('RGB',(1000,1500),'blue').save(b,'JPEG'); x['poster']=s.put_cover(b.getvalue()); s.save(x);s.db.close()
            entered=threading.Event(); release=threading.Event()
            def slow(*args):
                entered.set(); assert release.wait(10); return {'checked':1,'count':0,'errors':0}
            server=cineus.ThreadingHTTPServer(('127.0.0.1',0),cineus.Handler);server.daemon_threads=True; thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start(); url=f'http://127.0.0.1:{server.server_port}/'
            def call(action,payload={}):
                req=urllib.request.Request(url+'api',data=json.dumps({'action':action,'payload':payload}).encode(),headers={'X-Cineus-Token':cineus.TOKEN,'Content-Type':'application/json'})
                with urllib.request.urlopen(req,timeout=3) as r:return json.loads(r.read())
            try:
                with patch.object(cineus,'ROOT',root),patch.object(cineus,'Store',lambda **kw:Store(root,**kw)),patch.object(cineus,'release_check',side_effect=slow),ThreadPoolExecutor(max_workers=8) as pool:
                    f=pool.submit(call,'check')
                    try:
                        self.assertTrue(entered.wait(2));self.assertTrue(call('heartbeat')['ok']);self.assertEqual(call('state')['data']['items'][0]['title'],'Local anime');self.assertTrue(call('check')['data']['busy'])
                        def thumb(_):
                            with urllib.request.urlopen(url+'thumb/'+x['poster'],timeout=3) as r:return Image.open(io.BytesIO(r.read())).size
                        self.assertEqual(list(pool.map(thumb,range(6))),[(400,600)]*6)
                        self.assertFalse(f.done())
                    finally:release.set()
                    self.assertTrue(f.result()['ok'])
            finally:server.shutdown();server.server_close();thread.join()
    def test_stale_card_preserves_new_episodes(self):
        with tempfile.TemporaryDirectory() as td:
            s=Store(Path(td));x=new_item('anime');x.update(title='A',source='shiki',source_id='42',seasons=[dict(number=1,episodes=[ep(1)])]);x=s.save(x)
            import copy
            old=copy.deepcopy(x);x['release']={'count':2};x['seasons'][0]['episodes'].append(ep(2));s.save(x)
            old['seasons'][0]['episodes'][0].update(watched=True,rating=9);old['notes']='keep';result=cineus.dispatch(s,'save',{'item':old});self.assertEqual(result['release']['count'],2);self.assertEqual(len(result['seasons'][0]['episodes']),2);self.assertEqual(result['seasons'][0]['episodes'][0]['rating'],9);self.assertEqual(result['notes'],'keep');s.db.close()
    def test_read_only_request_store_does_not_reinitialize_database(self):
        with tempfile.TemporaryDirectory() as td:
            s=Store(Path(td));s.set('lang','en');s.db.close();s=Store(Path(td),initialize=False);self.assertEqual(s.get('lang'),'en');s.db.close()
if __name__=='__main__':unittest.main()
