import json,tempfile,unittest,sqlite3
from pathlib import Path
from unittest.mock import patch
from core import Store,new_item,ep,progress,STATUS
from cineus import dispatch,release_check
from providers import Online
from network import Network,NetworkError
from public_proxy import candidates,validate_proxy,find_proxy,probe

class Update29(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s=Store(Path(self.tmp.name))
    def tearDown(self):self.s.db.close();self.tmp.cleanup()
    def entry(self,kind='tv',status='watching',source='tvmaze'):
        x=new_item(kind);x.update(title='Example',status=status,source=source,source_id='1',seasons=[dict(number=1,episodes=[ep(1),ep(2)])],release={'count':2,'seasons':1,'last_number':'1:2'});x['seasons'][0]['episodes'][0].update(watched=True,rating=8);return self.s.save(x)
    def test_completed_all_and_manual_uncheck(self):
        for kind in ('tv','anime'):
            x=self.entry(kind);x['status']='watched';z=dispatch(self.s,'save',{'item':x,'mark_completed':True});self.assertEqual(z['progress'],[2,2]);self.assertEqual(z['seasons'][0]['episodes'][0]['rating'],8)
            z['seasons'][0]['episodes'][1]['watched']=False;z=dispatch(self.s,'save',{'item':z});self.assertEqual(z['status'],'watching');self.assertEqual(z['progress'],[1,2])
    def test_migration(self):
        self.assertNotIn('waiting',STATUS);x=self.entry();x['status']='waiting';self.s.db.execute('UPDATE media SET payload=? WHERE id=?',(json.dumps(x),x['id']));self.s.db.execute("DELETE FROM settings WHERE key='status_migration_29'");self.s.db.commit();self.s.db.close();self.s=Store(Path(self.tmp.name));self.assertEqual(self.s.by_id(x['id'])['status'],'watching');self.assertEqual(progress(self.s.by_id(x['id'])),(1,2))
    def test_new_release_for_completed_and_no_duplicates(self):
        x=self.entry(status='watched');o=Online();a=dict(x,release={'count':3,'seasons':1,'last_number':'1:3'},seasons=[dict(number=1,episodes=[ep(1),ep(2),ep(3)])])
        with patch.object(o,'details',return_value=a):
            r=release_check(self.s,o);self.assertEqual(r['checked'],1);self.assertEqual(r['count'],2);self.assertEqual(r['results'][0]['title'],'Example');self.assertEqual(self.s.by_id(x['id'])['status'],'watching');self.assertEqual(progress(self.s.by_id(x['id'])),(2,3));self.assertEqual(release_check(self.s,o)['count'],0)
        self.assertEqual(len(self.s.notifications()),2)
    def test_missing_and_provider_failure_report(self):
        self.entry(source='');self.entry(source='tmdb_tv');self.entry();self.entry();o=Online()
        with patch.object(o,'details',side_effect=NetworkError('TVmaze','timeout')) as f:
            r=release_check(self.s,o);self.assertEqual((r['errors'],r['skipped'],r['checked']),(1,3,0));f.assert_called_once();self.assertEqual(self.s.get('last_report')['errors'],1)
    def test_aired_count_increase(self):
        x=self.entry('anime','watched','shiki');x['release']['aired_count']=1;self.s.save(x);o=Online();a=dict(x,release=dict(x['release'],aired_count=2))
        with patch.object(o,'details',return_value=a):self.assertEqual(release_check(self.s,o)['count'],1)
    def test_public_proxy_scope_and_validation(self):
        self.assertTrue(validate_proxy('http://8.8.8.8:8080'));self.assertFalse(validate_proxy('http://127.0.0.1:8080'));self.assertFalse(validate_proxy('http://192.168.1.1:8080'));self.assertFalse(validate_proxy('http://user:pass@8.8.8.8:8080'));self.assertEqual(candidates('http://8.8.8.8:8080\nhttp://127.0.0.1:8080'),['http://8.8.8.8:8080'])
        n=Network('direct',public_proxy='http://8.8.8.8:8080',public_provider='TMDB');self.assertEqual(n.session('TMDB').proxies,{'https':'http://8.8.8.8:8080'});self.assertEqual(n.session('Shikimori').proxies,{})
    def test_select_fastest_successful_proxy(self):
        from unittest.mock import MagicMock
        r=MagicMock();r.__enter__.return_value=r;r.iter_content.return_value=[b'http://8.8.8.8:8080\nhttp://1.1.1.1:8080\nhttp://9.9.9.9:8080']
        with patch('requests.Session.get',return_value=r),patch('public_proxy.probe',side_effect=lambda p,n:{'http://8.8.8.8:8080':200,'http://1.1.1.1:8080':80,'http://9.9.9.9:8080':None}[p]):
            self.assertEqual(find_proxy('TMDB')['proxy'],'http://1.1.1.1:8080')
    def test_probe_never_sends_key(self):
        from unittest.mock import MagicMock
        r=MagicMock();r.__enter__.return_value=r;r.status_code=401;r.headers={'Content-Type':'application/json'}
        with patch('requests.Session.get',return_value=r) as g:
            self.assertIsNotNone(probe('http://8.8.8.8:8080','TMDB'));args,kw=g.call_args;self.assertTrue(kw['verify']);self.assertNotIn('api_key',args[0]);self.assertNotIn('Authorization',kw['headers'])
if __name__=='__main__':unittest.main()
