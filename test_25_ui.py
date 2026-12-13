import tempfile, shutil, json
from pathlib import Path
from playwright.sync_api import sync_playwright
from core import Store,new_item
from cineus import dispatch

def main():
    with tempfile.TemporaryDirectory() as td:
        s=Store(Path(td));s.set('auto_updates',False)
        for title,genres in [('91 Days',['Historical','History','Drama']),('Deadman Wonderland',['Shounen','Сёнен','Action'])]:
            x=new_item('anime');x.update(title=title,genres=genres,rating=8);s.db.execute('INSERT INTO media VALUES(?,?)',(x['id'],json.dumps(x)))
        s.db.commit();s.db.close()
        def call(action,payload):
            q=Store(Path(td))
            try:return {'ok':True,'data':dispatch(q,action,payload)}
            finally:q.db.close()
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage']);pg=b.new_page(viewport={'width':1360,'height':900});pg.set_default_timeout(5000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
            html=Path('ui/index.html').read_text().replace('__TOKEN__','test').replace('<link rel="stylesheet" href="/style.css">','').replace('<script src="/app.js"></script>','')
            pg.expose_function('localApi',call);pg.set_content(html);pg.add_style_tag(content=Path('ui/style.css').read_text());pg.evaluate("()=>{window.fetch=async (url,opts)=>{const d=JSON.parse(opts.body);const v=await localApi(d.action,d.payload);return {json:async()=>v}}}");pg.add_script_tag(content=Path('ui/app.js').read_text());pg.locator('.media-card').first.wait_for()
            pg.get_by_role('button',name='Фильтры',exact=True).click();assert pg.locator('input[name=genres][value=Historical]').count()==0;assert pg.locator('input[name=genres][value=History]').count()==1;assert pg.locator('input[name=genres][value=Shounen]').count()==1;assert pg.locator('.genre-grid').get_by_text('Историческое',exact=True).count()==1;assert pg.locator('.genre-grid').get_by_text('Сёнэн',exact=True).count()==1
            pg.locator('input[name=genres][value=History]').check();pg.get_by_role('button',name='Применить').click();assert pg.locator('.media-card').count()==1;assert '91 Days' in pg.locator('.media-card').inner_text()
            pg.evaluate("()=>{filters={}; S.settings.lang='en';render();filterDialog()}");assert pg.locator('.genre-grid').get_by_text('History',exact=True).count()==1;assert pg.locator('.genre-grid').get_by_text('Shounen',exact=True).count()==1;pg.locator('input[name=genres][value=Shounen]').check();pg.get_by_role('button',name='Apply').click();assert pg.locator('.media-card').count()==1;assert 'Deadman Wonderland' in pg.locator('.media-card').inner_text();assert not errors,errors
            b.close();print('2.5 UI: old genres consolidated; Russian/English filters select correct titles')
if __name__=='__main__':main()
