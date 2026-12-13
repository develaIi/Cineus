import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from core import Store, new_item, ep, match
from genre_catalog import canonical_genres, GENRES
from providers import Online
from cineus import dispatch

class GenreTests(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(canonical_genres(['Historical','History','исторический','Историческое','Shounen','Shōnen','Сёнэн','Сенен','SCI-FI','Science-Fiction','Научная фантастика','Film-Noir','фильм нуар','Новый жанр','новый жанр']), ['History','Shounen','Science Fiction','Film Noir','Новый жанр'])
        self.assertEqual(GENRES['History'],'Историческое');self.assertEqual(GENRES['Shounen'],'Сёнэн')
    def test_all_catalog_roundtrips(self):
        for en,ru in GENRES.items():self.assertEqual(canonical_genres([ru,en]),[en])
    def test_legacy_and_import(self):
        with tempfile.TemporaryDirectory() as td:
            s=Store(Path(td));x=new_item('anime');x.update(title='91 Days',genres=['Historical','History','Drama'],rating=9,notes='Keep me',seasons=[dict(number=1,episodes=[dict(ep(1),watched=True,rating=8)])]);s.db.execute('INSERT INTO media VALUES(?,?)',(x['id'],json.dumps(x)));s.db.commit()
            z=s.all()[0];self.assertEqual(z['genres'],['History','Drama']);self.assertEqual(z['notes'],x['notes']);self.assertEqual(z['rating'],9);self.assertEqual(z['seasons'][0]['episodes'][0]['rating'],8)
            self.assertTrue(match(z,genres=['Historical']));self.assertTrue(match(z,genres=['Историческое']));self.assertFalse(match(z,genres=['Shounen']))
            self.assertEqual(dispatch(s,'state',{})['items'][0]['genres'],['History','Drama']);s.save(z);self.assertEqual(json.loads(s.db.execute('SELECT payload FROM media').fetchone()[0])['genres'],['History','Drama']);s.db.close()
    def test_providers(self):
        o=Online();self.assertEqual(o.shiki_summary(dict(id=1,name='91 Days',genres=[{'name':'Historical','russian':'Историческое'},{'name':'Shounen','russian':'Сёнен'}]))['genres'],['History','Shounen'])
        self.assertEqual(o.ji_summary(dict(mal_id=1,title='Deadman Wonderland',genres=[{'name':'Action'}],themes=[{'name':'Survival'}],demographics=[{'name':'Shounen'}]))['genres'],['Action','Survival','Shounen'])
        self.assertEqual(o.kp_summary(dict(filmId=1,nameRu='Фильм',genres=[{'genre':'история'},{'genre':'фантастика'}]),'movie')['genres'],['History','Science Fiction'])
        self.assertEqual(o.maze_summary(dict(id=1,name='Series',genres=['Science-Fiction','History']))['genres'],['Science Fiction','History'])
        with patch.object(o,'tm',side_effect=[dict(id=1,title='Movie',genres=[{'name':'History'}]),dict(title='Фильм')]):self.assertEqual(o.details(dict(source='tmdb_movie',kind='movie',source_id='1'))['genres'],['History'])

if __name__=='__main__':unittest.main()
