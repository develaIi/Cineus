import io, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from PIL import Image
from core import Store,new_item,ep,regions,match
from network import Network
from providers import Online
from cineus import dispatch

def jpg():
    out=io.BytesIO();Image.new('RGB',(20,30),'red').save(out,'JPEG');return out.getvalue()

def response(code,headers=None,data=b''):
    r=MagicMock();r.__enter__.return_value=r;r.status_code=code;r.headers=headers or {};r.iter_content.return_value=[data];return r

class Covers24(unittest.TestCase):
    def test_redirect(self):
        a='https://shikimori.one/system/animes/original/1.jpg';b='https://desu.shikimori.io/uploads/poster/animes/1/x.jpeg'
        with patch('requests.Session.get',side_effect=[response(302,{'Location':b}),response(200,{'Content-Type':'image/jpeg'},jpg())]) as g:
            self.assertEqual(Network().download(a),jpg());self.assertEqual(g.call_args.args[0],b)
        with patch('requests.Session.get',return_value=response(302,{'Location':'https://127.0.0.1/x'})) as g:
            self.assertEqual(Network().download(a),b'');self.assertEqual(g.call_count,1)
    def test_graphql_parse(self):
        r=response(200);r.json.return_value={'data':{'animes':[{'id':'1','malId':'42','poster':{'originalUrl':'https://desu.shikimori.one/uploads/poster/animes/1/x.jpeg'}}]}}
        with patch('requests.Session.post',return_value=r) as post:
            self.assertEqual(Network().shiki_poster('1')['malId'],'42');self.assertEqual(post.call_args.kwargs['json']['variables'],{'ids':'1'})
    def test_cover_fallback(self):
        o=Online();x={'source':'shiki','source_id':'1','poster_url':'https://shikimori.one/old.jpg'};new='https://desu.shikimori.one/new.jpg';row={'id':'1','malId':'42','poster':{'originalUrl':new}}
        with patch.object(o.net,'shiki_poster',return_value=row),patch.object(o,'download',side_effect=[b'not an image',jpg()]):
            self.assertEqual(o.cover_data(x),(jpg(),new))
        with patch.object(o.net,'shiki_poster',return_value=row),patch.object(o,'download',side_effect=[b'',b'']):
            self.assertEqual(o.cover_data(x),(b'', ''))
    def test_repair_preserves(self):
        with tempfile.TemporaryDirectory() as td:
            s=Store(Path(td));x=new_item('anime');e=ep(1);e.update(watched=True,rating=9);x.update(title='Anime',source='shiki',source_id='1',rating=8,notes='keep',countries=['JP'],seasons=[{'number':1,'episodes':[e]}]);s.save(x)
            with patch.object(Online,'cover_data',return_value=(jpg(),'https://desu.shikimori.one/x.jpg')) as f:
                z=dispatch(s,'repair_cover',{'id':x['id']});self.assertTrue(s.cover(z['poster']));self.assertEqual(z['rating'],8);self.assertEqual(z['notes'],'keep');self.assertEqual(z['seasons'][0]['episodes'][0]['rating'],9);self.assertIn('JP',z['regions']);dispatch(s,'repair_cover',{'id':x['id']});f.assert_called_once()
            s.db.close()
    def test_japan(self):
        self.assertEqual(regions(['JP']),{'JP'});self.assertEqual(regions(['JP','KR']),{'JP','OTHER'});self.assertEqual(regions(['US','CA']),{'NA'})
    def test_graphql_poster_field(self):
        o=Online();x=o.shiki_summary({'id':1,'name':'Anime','poster':{'originalUrl':'//desu.shikimori.one/a.jpg'}});self.assertEqual(x['poster_url'],'https://desu.shikimori.one/a.jpg')
if __name__=='__main__':unittest.main()
