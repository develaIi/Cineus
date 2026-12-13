import unittest, tempfile, io
from pathlib import Path
from PIL import Image
from core import Store,new_item,ep,effective,season_rating,progress,merge_episodes,match,regions,identity
from providers import Online

class TestCineus(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.s=Store(self.root/'data')
        x=new_item('tv'); x.update(title='Black Mirror',title_ru='Чёрное зеркало',genres=['Drama','Mystery'],countries=['GB','US'],status='watching',year=2011,source='tmdb_tv',source_id='42009',notes='Personal note',collections=['Sci-fi']); x['seasons']=[dict(number=1,title='',episodes=[ep(1,'One'),ep(2,'Two'),ep(3,'Three')]),dict(number=2,title='',episodes=[ep(1,'Four')])]; x['seasons'][0]['episodes'][0].update(watched=True,rating=8); x['seasons'][0]['episodes'][1].update(watched=True,rating=9); x['seasons'][1]['episodes'][0].update(watched=True,rating=10); self.x=self.s.save(x)
    def tearDown(self): self.s.db.close(); self.tmp.cleanup()
    def test_scoring(self):
        self.assertEqual(effective(self.x),9); self.assertEqual(season_rating(self.x['seasons'][0]),8.5); self.assertEqual(progress(self.x),(3,4)); self.x['rating']=10; self.assertEqual(effective(self.x),10); self.x['rating']=None; self.assertEqual(effective(self.x),9)
        self.x['seasons'][1]['episodes'][0]['rating']=8; self.assertEqual(effective(self.x),8.5)
    def test_filter(self):
        self.assertTrue(match(self.x,kind='tv',genres=['Mystery','Drama'],minimum=8,year_min=2010,region='NA',query='чёрное')); self.assertTrue(match(self.x,region='EU')); self.assertFalse(match(self.x,year_max=2000)); self.assertFalse(match(self.x,genres=['Comedy'])); self.assertFalse(match(self.x,staged=True))
    def test_merge_episodes(self):
        out=merge_episodes(self.x['seasons'],[dict(number=1,title='',episodes=[ep(1,'New'),ep(4,'Extra')])]); self.assertEqual(out[0]['episodes'][0]['rating'],8); self.assertEqual(len(out[0]['episodes']),4); self.assertEqual(out[0]['episodes'][0]['title'],'One')
    def test_backup_excel(self):
        buf=io.BytesIO(); Image.new('RGB',(50,80),'blue').save(buf,format='PNG'); self.x['poster']=self.s.put_cover(buf.getvalue()); self.s.save(self.x); self.s.set('tmdb_key','SECRET'); self.s.notify(self.x['id'],{'ru':'Новость','en':'News'}); path=self.s.backup(self.root/'backup.zip'); other=Store(self.root/'other'); other.restore(path); y=other.all()[0]; self.assertEqual(progress(y),(3,4)); self.assertTrue(other.cover(y['poster'])); self.assertIsNone(other.get('tmdb_key')); self.assertEqual(len(other.notifications()),1); other.db.close()
        excel=self.root/'library.xlsx'; self.s.export_excel(excel); self.assertEqual(self.s.import_excel(excel),1); staged=[z for z in self.s.all() if z['staged']][0]; self.assertEqual(progress(staged),(3,4)); self.assertEqual(staged['notes'],self.x['notes']); self.assertTrue(self.s.cover(staged['poster']))
    def test_provider_summary(self):
        o=Online(); x=o.tm_summary({'id':1,'name':'Series','first_air_date':'2020-05-01'},'tv'); self.assertEqual(identity(x),('tmdb_tv','1')); self.assertEqual(x['year'],2020); a=o.ji_summary({'mal_id':5,'title':'Anime','title_english':'Anime EN','aired':{'from':'2021-01-01'}}); self.assertEqual(a['year'],2021)

if __name__=='__main__': unittest.main()
