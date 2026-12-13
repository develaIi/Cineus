"""Chromium smoke and bounded-card regression test (not a Windows WebView2 test)."""
import os, sys, tempfile, subprocess, time, io, json, urllib.request
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright
from core import Store,new_item

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); s=Store(root);s.set('auto_updates',False)
        im=Image.new('RGB',(1000,1500),'#224c7c'); buf=io.BytesIO();im.save(buf,format='JPEG'); cover=s.put_cover(buf.getvalue())
        for i in range(125):
            x=new_item('movie');x.update(title=f'Test {i:03d}',title_ru=f'Тест {i:03d}',year=2000+i%25,genres=['Mystery' if i%2 else 'Drama'],rating=8 if i%2 else 9,poster=cover,status='watched',added=f'2025-01-01T00:{i//60:02d}:{i%60:02d}');s.save(x)
        s.db.close()
        p=subprocess.Popen([sys.executable,'cineus.py','--browser'],stdout=subprocess.PIPE,text=True,env={**os.environ,'CINEUS_DATA_DIR':td}); url=p.stdout.readline().strip()
        try:
            with urllib.request.urlopen(url+'thumb/'+cover) as r:
                assert Image.open(io.BytesIO(r.read())).size==(400,600);assert 'max-age' in r.headers['Cache-Control']
            with sync_playwright() as pw:
                b=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-dev-shm-usage']);ctx=b.new_context(viewport={'width':1360,'height':880});pg=ctx.new_page();pg.set_default_timeout(5000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
                # Browser network is restricted in this environment; use actual Python API
                # through a test bridge, with UI code loaded directly.
                import re,base64
                html=urllib.request.urlopen(url).read().decode();tok=re.search(r'name="cineus-token" content="([^"]+)"',html)[1]
                def call(action,payload):
                    request=urllib.request.Request(url+'api',data=json.dumps({'action':action,'payload':payload}).encode(),headers={'Content-Type':'application/json','X-Cineus-Token':tok})
                    with urllib.request.urlopen(request) as r:return json.loads(r.read())
                pg.expose_function('localApi',call)
                pg.set_content(html.replace('<link rel="stylesheet" href="/style.css">','').replace('<script src="/app.js"></script>',''))
                pg.add_style_tag(content=Path('ui/style.css').read_text())
                pg.evaluate("""()=>{window.fetch=async (url,opts)=>{const d=JSON.parse(opts.body);const v=await localApi(d.action,d.payload);return {json:async()=>v}}}""")
                pg.add_script_tag(content=Path('ui/app.js').read_text());pg.locator('.media-card').first.wait_for(timeout=10000)
                assert pg.locator('.media-card').count()==40
                pg.locator('.sidebar-toggle').click();assert pg.locator('#sidebar').is_hidden();pg.wait_for_timeout(250);pg.evaluate('refresh()');pg.locator('.media-card').first.wait_for();assert pg.locator('#sidebar').is_hidden();pg.locator('.sidebar-toggle').click();assert pg.locator('#sidebar').is_visible()
                pg.get_by_role('button',name='Фильтры',exact=True).click();pg.locator('select[name=ymin]').select_option('2010');pg.locator('select[name=min]').select_option('8');pg.locator('input[name=genres][value=Mystery]').check();assert pg.locator('.genre-grid input').first.evaluate('e=>e.getBoundingClientRect().width')==17
                pg.screenshot(path='/tmp/cineus22_regression_filters.png');pg.get_by_role('button',name='Применить').click();assert 0<pg.locator('.media-card').count()<40
                pg.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'л',code:'KeyK',ctrlKey:true,bubbles:true}))");assert pg.locator('#q').evaluate('e=>document.activeElement===e');assert pg.locator('#searchOverlay').evaluate("e=>getComputedStyle(e).backdropFilter")=='blur(4px)';pg.locator('#q').fill('Тест 012');pg.wait_for_timeout(200);assert pg.locator('.search-result').count()==1;pg.screenshot(path='/tmp/cineus22_regression_search.png');pg.keyboard.press('Enter');assert pg.locator('.media-card').count()==1
                pg.keyboard.press('Control+k');assert pg.locator('#q').is_visible();pg.keyboard.press('Escape');assert pg.locator('#searchOverlay').count()==0
                pg.locator('#sidebar .nav').first.click();assert pg.locator('.media-card').count()==40
                cdp=ctx.new_cdp_session(pg);cdp.send('HeapProfiler.enable');cdp.send('HeapProfiler.collectGarbage');before=cdp.send('Runtime.getHeapUsage')['usedSize']
                for i in range(20):
                    pg.locator('.page-controls button').last.click();assert pg.locator('.media-card').count()==40;pg.locator('.page-controls button').first.click();pg.keyboard.press('Control+k');pg.keyboard.press('Escape')
                cdp.send('HeapProfiler.collectGarbage');after=cdp.send('Runtime.getHeapUsage')['usedSize'];print(f'JavaScript heap after GC: {before/1048576:.2f} -> {after/1048576:.2f} MiB (20 cycles; not total RAM)');assert after-before<10*1048576
                assert not errors,errors;print('UI regression passed');b.close()
        finally:p.terminate();p.wait()
if __name__=='__main__':main()
