import io,tempfile,unittest
from unittest.mock import patch
from PIL import Image
from core import Store,new_item
from network import Network,NetworkError
class Features(unittest.TestCase):
    def test_old_cover_removed(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d);b=io.BytesIO();Image.new('RGB',(5,5)).save(b,'PNG')
            x=new_item();x.update(title='a',poster=s.put_cover(b.getvalue()));s.save(x);s.delete(x['id'])
            self.assertEqual(list(s.covers.iterdir()),[]);s.db.close()
    def test_relay_failover_and_images(self):
        n=Network(public_proxy='http://8.8.8.8:80,http://1.1.1.1:80',public_provider='TMDB')
        with patch.object(n,'_request',side_effect=[NetworkError('TMDB','proxy'),{'ok':1}]):
            self.assertEqual(n.request('TMDB','/x'),{'ok':1})
        with patch.object(n,'_fetch_image',return_value=b'i') as f:
            n.fetch_image('https://image.tmdb.org/t/p/w500/a.jpg')
            self.assertEqual(f.call_args.args[2],'http://8.8.8.8:80')
if __name__=='__main__':unittest.main()
