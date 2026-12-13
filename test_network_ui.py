"""Chromium UI checks with fixture network responses; not live service tests."""
import tempfile, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
from core import Store,new_item
from cineus import dispatch

def main():
    with tempfile.TemporaryDirectory() as td:
        s=Store(Path(td));s.set('auto_updates',False);x=new_item();x['title']='Existing';s.save(x)
        seen=[];fail_search=False
        def call(action,payload):
            nonlocal fail_search
            seen.append((action,payload))
            if action=='diagnostics':return {'ok':True,'data':{'ok':False,'provider':'TMDB','code':'connection','message':'TMDB: Не удалось подключиться.'}}
            if action=='search':
                if fail_search:return {'ok':False,'error':'TMDB: Не удалось подключиться.'}
                x=new_item();x.update(title='The Lincoln Lawyer',title_ru='Линкольн для адвоката',source='kp_movie',source_id='1',year=2011)
                return {'ok':True,'data':{'items':[x],'provider':'Kinopoisk','warnings':['TMDB: Не удалось подключиться.']}}
            # SQLite objects must be opened on the calling thread.
            q=Store(Path(td))
            try:return {'ok':True,'data':dispatch(q,action,payload)}
            finally:q.db.close()
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage']);pg=b.new_page(viewport={'width':1360,'height':880});pg.set_default_timeout(5000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
            html=Path('ui/index.html').read_text().replace('__TOKEN__','test').replace('<link rel="stylesheet" href="/style.css">','').replace('<script src="/app.js"></script>','')
            pg.expose_function('localApi',call);pg.set_content(html);pg.add_style_tag(content=Path('ui/style.css').read_text());pg.evaluate("""()=>{window.fetch=async (url,opts)=>{const d=JSON.parse(opts.body);const v=await localApi(d.action,d.payload);return {json:async()=>v}}}""");pg.add_script_tag(content=Path('ui/app.js').read_text())
            pg.locator('.media-card').first.wait_for();pg.locator('#sidebar .nav').filter(has_text='Настройки').click();pg.locator('input[name=kp_key]').fill('test-key');pg.locator('select[name=provider]').select_option('kp');pg.locator('select[name=proxy_mode]').select_option('custom');pg.locator('input[name=proxy_url]').fill('http://127.0.0.1:8080');pg.locator('.test-network[data-provider=TMDB]').click();pg.locator('#networkStatus.error').wait_for();assert 'Не удалось' in pg.locator('#networkStatus').inner_text();assert next(p for a,p in reversed(seen) if a=='diagnostics')['settings']['kp_key']=='test-key';pg.get_by_role('button',name='Сохранить настройки').click();pg.wait_for_timeout(300);assert s.get('kp_key')=='test-key';assert s.get('provider')=='kp';pg.locator('#sidebar .nav').first.click();pg.get_by_role('button',name='Добавить',exact=True).click();pg.locator('input[name=q]').fill('Линкольн для адвоката');pg.get_by_role('button',name='Найти',exact=True).click();pg.locator('#addResults .media-card').wait_for();assert 'Источник: Kinopoisk' in pg.locator('#addResults').inner_text();assert 'Автоматическое переключение' in pg.locator('#addResults').inner_text();fail_search=True;pg.get_by_role('button',name='Найти',exact=True).click();pg.locator('#addResults .error').wait_for();pg.get_by_role('button',name='Настройки подключения').click();pg.locator('#settingsForm').wait_for();assert not errors,errors;print('Network UI regression passed');b.close()
        s.db.close()
if __name__=='__main__':main()
