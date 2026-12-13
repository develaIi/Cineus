import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from core import Store,new_item
from providers import Online
from network import NetworkError, valid_poster
from cineus import dispatch

SHIKI={'id':16498,'name':'Shingeki no Kyojin','russian':'Атака титанов','english':['Attack on Titan'],'image':{'original':'/system/animes/original/16498.jpg'},'aired_on':'2013-04-07','episodes':25,'episodes_aired':25,'score':'8.5','duration':24,'genres':[{'name':'Action'}]}
class Update23(unittest.TestCase):
    def test_anime_uses_shiki_only(self):
        o=Online()
        with patch.object(o,'shiki',return_value=[SHIKI]) as sh:
            for name in ('Attack on Titan','Атака титанов'):
                r=o.search_info(name,'anime'); self.assertEqual(r['provider'],'Shikimori');self.assertEqual(r['items'][0]['title_ru'],'Атака титанов');self.assertTrue(valid_poster(r['items'][0]['poster_url']))
                self.assertEqual(sh.call_args.kwargs['search'],name)
    def test_details_related(self):
        o=Online();x=o.shiki_summary(SHIKI); sequel={'id':25777,'name':'Shingeki no Kyojin Season 2','russian':'Атака титанов 2'}
        def sh(path,**p):return [{'anime':sequel,'relation':'Sequel'}] if path.endswith('/related') else SHIKI
        with patch.object(o,'shiki',side_effect=sh):
            a=o.details(x);self.assertEqual(len(a['seasons'][0]['episodes']),25);self.assertEqual(a['title'],'Attack on Titan');self.assertEqual(a['release']['sequel_ids'],['25777']);self.assertEqual(o.related(x,True)[0]['source'],'shiki')
        with patch.object(o,'shiki',side_effect=NetworkError('Shikimori','timeout')):
            with self.assertRaises(NetworkError):o.details(x)
    def test_legacy_jikan_verified_mapping(self):
        o=Online();x=new_item('anime');x.update(source='jikan',source_id='1')
        with patch.object(o.net,'shiki_poster',return_value={'id':'42','malId':'1'}),patch.object(o,'shiki_details',return_value={'ok':True}) as sh:
            self.assertEqual(o.details(x,False),{'ok':True});self.assertEqual(sh.call_args.args[0]['source_id'],'42')
        with patch.object(o.net,'shiki_poster',return_value={'id':'42','malId':'2'}):
            with self.assertRaises(NetworkError):o.details(x,False)
    def test_aliases_persist(self):
        o=Online(kp_key='key');x=new_item();x.update(source='kp_movie',source_id='1')
        def kp(path,**p):return [{'professionKey':'ACTOR','nameEn':'Tom Hanks','nameRu':'Том Хэнкс'}] if path=='/v1/staff' else {'kinopoiskId':1,'nameRu':'Фильм','nameOriginal':'Film','type':'FILM'}
        with patch.object(o,'kp',side_effect=kp):a=o.details(x)
        with tempfile.TemporaryDirectory() as td:
            s=Store(Path(td));s.save(a);self.assertEqual(s.all()[0]['person_aliases']['cast']['Tom Hanks'],['Tom Hanks','Том Хэнкс']);s.db.close()
if __name__=='__main__':unittest.main()
