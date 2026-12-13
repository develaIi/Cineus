import unittest, tempfile, zipfile, json
from unittest.mock import patch, MagicMock
from pathlib import Path
import requests
from providers import Online
from network import Network, NetworkError, valid_poster, redact
from core import Store, new_item, ep, merge_episodes
from cineus import dispatch

class NetworkTests(unittest.TestCase):
    def test_errors_no_credentials(self):
        n=Network(lang='ru')
        for exc,code in [(requests.ConnectionError('https://api.example/?api_key=SECRET'),'connection'),(requests.Timeout('SECRET'),'timeout'),(requests.exceptions.ProxyError('SECRET'),'proxy'),(requests.exceptions.SSLError('SECRET'),'tls')]:
            with patch('requests.Session.get',side_effect=exc):
                with self.assertRaises(NetworkError) as ctx:n.request('TMDB','/configuration')
                self.assertEqual(ctx.exception.code,code);self.assertNotIn('SECRET',str(ctx.exception))
        for status,code in [(401,'auth'),(403,'forbidden'),(407,'proxy'),(429,'quota'),(402,'quota'),(503,'server')]:
            with patch('requests.Session.get') as get:
                get.return_value.__enter__.return_value.status_code=status
                with self.assertRaises(NetworkError) as ctx:n.request('TMDB','/configuration')
                self.assertEqual(ctx.exception.code,code)
    def test_auth_modes(self):
        for key in ['a'*32,'b'*100]:
            o=Online(key)
            with patch.object(o.net,'request',return_value={}) as r:
                self.assertTrue(o.diagnostics('TMDB'))
                args=r.call_args.args
                if len(key)==32:self.assertEqual(args[2]['api_key'],key);self.assertEqual(args[3],{})
                else:self.assertEqual(args[3]['Authorization'],'Bearer '+key);self.assertNotIn('api_key',args[2])
    def test_proxy(self):
        for mode,trust in [('system',True),('direct',False),('custom',False)]:
            with Network(mode,'http://127.0.0.1:8080').session() as s:
                self.assertEqual(s.trust_env,trust)
                if mode=='custom':self.assertEqual(s.proxies['https'],'http://127.0.0.1:8080')
        with self.assertRaises(NetworkError):Network('custom','bad').session()
        self.assertTrue(valid_poster('https://static.tvmaze.com/a.jpg'));self.assertFalse(valid_poster('http://127.0.0.1/a'));self.assertFalse(valid_poster('https://static.tvmaze.com@evil.example/a'))
        self.assertNotIn('secret',redact('https://proxy:secret@foo/bar?api_key=secret'))
    def test_movie_fallback(self):
        o=Online('a'*32,'kp')
        with patch.object(o,'tm',side_effect=NetworkError('TMDB','connection')),patch.object(o,'kp',return_value={'films':[{'filmId':1,'nameRu':'Линкольн для адвоката','nameEn':'The Lincoln Lawyer','type':'FILM','year':'2011','genres':[{'genre':'детектив'}],'countries':[{'country':'США'}]}]}) as k:
            r=o.search_info('Линкольн для адвоката','movie');self.assertEqual(r['provider'],'Kinopoisk');self.assertEqual(r['items'][0]['title_ru'],'Линкольн для адвоката');self.assertEqual(r['items'][0]['genres'],['Mystery']);self.assertEqual(r['items'][0]['countries'],['US']);self.assertTrue(r['warnings']);self.assertEqual(k.call_args.kwargs['keyword'],'Линкольн для адвоката')
    def test_tv_fallback(self):
        o=Online('a'*32)
        with patch.object(o,'tm',side_effect=NetworkError('TMDB','connection')),patch.object(o,'maze',return_value=[{'show':{'id':2,'name':'The Lincoln Lawyer','premiered':'2022-05-13','genres':['Drama']}}]):
            r=o.search_info('The Lincoln Lawyer','tv');self.assertEqual(r['provider'],'TVmaze');self.assertEqual(r['items'][0]['source'],'tvmaze')
    def test_kp_seasons(self):
        o=Online(kp_key='key');x=new_item('tv');x.update(source='kp_tv',source_id='1')
        def kp(path,**params):
            if path.endswith('/seasons'):return {'items':[{'number':1,'episodes':[{'episodeNumber':1,'nameRu':'Первая','nameEn':'First','releaseDate':'2020-01-01'}]}]}
            if path.endswith('/staff'):return [{'professionKey':'ACTOR','nameEn':'Actor'}]
            return {'kinopoiskId':1,'nameRu':'Сериал','nameOriginal':'Show','type':'TV_SERIES'}
        with patch.object(o,'kp',side_effect=kp):a=o.details(x)
        self.assertEqual(a['seasons'][0]['episodes'][0]['title_ru'],'Первая');self.assertEqual(a['release']['count'],1);self.assertEqual(a['cast'],['Actor'])
    def test_maze_details(self):
        o=Online();x=new_item('tv');x.update(source='tvmaze',source_id='2')
        def maze(path):
            if path.endswith('/episodes'):return [{'number':1,'season':1,'name':'Pilot','airdate':'2020-01-01'}]
            return {'id':2,'name':'Show'}
        with patch.object(o,'maze',side_effect=maze):a=o.details(x,False)
        self.assertEqual(a['release']['last_number'],'1:1');self.assertEqual(a['seasons'][0]['episodes'][0]['title'],'Pilot')
    def test_settings_diagnostics_backup(self):
        with tempfile.TemporaryDirectory() as td:
            s=Store(Path(td));x=new_item();x['title']='Existing';s.save(x)
            dispatch(s,'settings',dict(tmdb_key='oldkey',kp_key='kpsecret',proxy_url='http://user:pass@127.0.0.1:8080',proxy_mode='custom',provider='kp'))
            with patch.object(Online,'diagnostics',side_effect=NetworkError('TMDB','auth')):
                r=dispatch(s,'diagnostics',{'provider':'TMDB','settings':{'tmdb_key':'unsaved'}});self.assertEqual(r['code'],'auth');self.assertEqual(s.get('tmdb_key'),'oldkey')
            state=dispatch(s,'state',{});self.assertEqual(state['settings']['provider'],'kp');self.assertEqual(len(state['items']),1)
            path=s.backup(Path(td)/'test.zip')
            with zipfile.ZipFile(path) as z:d=json.loads(z.read('library.json'))
            for k in ('tmdb_key','kp_key','proxy_url'):self.assertNotIn(k,d['settings'])
            s.db.close()
if __name__=='__main__':unittest.main()
