import tempfile, shutil, io
from pathlib import Path
from playwright.sync_api import sync_playwright
from unittest.mock import patch
from core import Store,new_item
from cineus import dispatch
from providers import Online
from PIL import Image

def main():
    with tempfile.TemporaryDirectory() as td:
        s=Store(Path(td));s.set('auto_updates',False)
        x=new_item('anime');x.update(title='Test Anime',countries=['JP'],source='shiki',source_id='42',rating=8);s.save(x)
        y=new_item();y.update(title='Other',countries=['KR']);s.save(y);s.db.close()
        buf=io.BytesIO();Image.new('RGB',(20,30),'red').save(buf,'JPEG')
        def call(action,payload):
            q=Store(Path(td))
            try:
                with patch.object(Online,'cover_data',return_value=(buf.getvalue(),'https://desu.shikimori.one/x.jpg')):return {'ok':True,'data':dispatch(q,action,payload)}
            finally:q.db.close()
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage']);pg=b.new_page(viewport={'width':1360,'height':900});pg.set_default_timeout(5000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
            html=Path('ui/index.html').read_text().replace('__TOKEN__','test').replace('<link rel="stylesheet" href="/style.css">','').replace('<script src="/app.js"></script>','')
            pg.expose_function('localApi',call);pg.set_content(html);pg.add_style_tag(content=Path('ui/style.css').read_text());pg.evaluate("()=>{window.fetch=async (url,opts)=>{const d=JSON.parse(opts.body);const v=await localApi(d.action,d.payload);return {json:async()=>v}}}");pg.add_script_tag(content=Path('ui/app.js').read_text());pg.locator('.media-card').first.wait_for()
            assert '/remote-cover' not in pg.evaluate("poster(S.items.find(x=>x.source==='shiki'))") # 2.6: saved items use local images only
            assert 'shiki=42' in pg.evaluate("poster({...S.items.find(x=>x.source==='shiki'),id:'new-preview'})")
            pg.get_by_role('button',name='Фильтры',exact=True).click();pg.locator('.region-choice').filter(has_text='Япония').click();pg.get_by_role('button',name='Применить').click();assert pg.locator('.media-card').count()==1
            pg.locator('.media-card').first.click();pg.get_by_role('button',name='Восстановить обложку').click();pg.get_by_role('button',name='Восстановить обложку').wait_for(state='detached');assert pg.locator('.country-tag').filter(has_text='Япония').count()==1;assert not errors,errors
            q=Store(Path(td));z=next(x for x in q.all() if x['kind']=='anime');assert q.cover(z['poster']);assert z['rating']==8;q.db.close();b.close();print('2.4 UI: Japan filter and poster recovery passed')
if __name__=='__main__':main()
