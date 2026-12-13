import shutil,tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
from core import Store,new_item
from cineus import dispatch

def main():
    with tempfile.TemporaryDirectory() as td:
        s=Store(Path(td));s.set('auto_updates',True);x=new_item('anime');x.update(title='Local anime',source='shiki',source_id='42',status='waiting',poster_url='https://shikimori.one/test.jpg');s.save(x);s.db.close()
        def call(action,payload):
            q=Store(Path(td));
            try:return {'ok':True,'data':dispatch(q,action,payload)}
            finally:q.db.close()
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage']);pg=b.new_page(viewport={'width':1360,'height':900});pg.set_default_timeout(5000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)));pg.clock.install()
            html=Path('ui/index.html').read_text().replace('__TOKEN__','test').replace('__SAFE__','1').replace('__EXTERNAL__','0').replace('<link rel="stylesheet" href="/style.css">','').replace('<script src="/app.js"></script>','')
            pg.expose_function('localApi',call);pg.set_content(html);pg.add_style_tag(content=Path('ui/style.css').read_text());pg.evaluate('''()=>{window.calls=[];window.fetch=async (url,opts)=>{const d=JSON.parse(opts.body);calls.push(d.action);if(d.action==='check'){await new Promise(r=>window.finishCheck=r);return {json:async()=>({ok:true,data:{checked:1,count:0,errors:0}})}}const v=await localApi(d.action,d.payload);return {json:async()=>v}}}''');pg.add_script_tag(content=Path('ui/app.js').read_text());pg.locator('.media-card').first.wait_for();assert pg.locator('.media-card img').count()==0;assert 'check' not in pg.evaluate('calls');assert pg.locator('body').evaluate("e=>e.classList.contains('compatibility')")
            pg.locator('.media-card').click();pg.locator('.modal .close').wait_for();pg.clock.fast_forward(61000);assert 'check' not in pg.evaluate('calls');pg.locator('.modal .close').click();pg.clock.fast_forward(61000);pg.wait_for_function("calls.includes('check')");pg.locator('.media-card').click();pg.locator('.modal .close').click();pg.locator('.media-card').click();pg.evaluate('finishCheck()');pg.wait_for_function("calls.filter(x=>x==='state').length>=2");pg.locator('.modal .close').click();pg.keyboard.press('Control+k');assert pg.locator('#searchOverlay').evaluate("e=>getComputedStyle(e).backdropFilter")=='none';pg.keyboard.press('Escape');assert not errors,errors;b.close();print('2.6 UI: offline startup; deferred network check; responsive modal while check pending; compatibility styles passed')
if __name__=='__main__':main()
