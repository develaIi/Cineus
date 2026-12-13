"""UI regression test with fixture network results (no public network calls)."""
import tempfile, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
from core import Store,new_item,ep
from cineus import dispatch

def main():
    with tempfile.TemporaryDirectory() as td:
        s=Store(Path(td));s.set('auto_updates',False);x=new_item('anime');x.update(title='Local anime',source='shiki',source_id='42',status='watching',seasons=[dict(number=1,episodes=[ep(1),ep(2)])]);s.save(x);s.db.close()
        def call(action,payload):
            q=Store(Path(td))
            try:
                if action=='check':
                    q.notify(x['id'],{'ru':'Новая серия','en':'New episode'});r=dict(checked=1,count=1,errors=0,skipped=0,results=[dict(title='Local anime',state='checked',news=1)],date='2026-12-13T10:00:00');q.set('last_report',r);return {'ok':True,'data':r}
                if action=='find_proxy':return {'ok':True,'data':dict(ok=True,proxy='http://8.8.8.8:8080',latency=42,provider='TMDB',tested=24)}
                return {'ok':True,'data':dispatch(q,action,payload)}
            finally:q.db.close()
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage']);pg=b.new_page(viewport={'width':1360,'height':900});pg.set_default_timeout(5000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)));pg.on('dialog',lambda d:d.accept())
            html=Path('ui/index.html').read_text().replace('__TOKEN__','test').replace('<link rel="stylesheet" href="/style.css">','').replace('<script src="/app.js"></script>','');pg.expose_function('localApi',call);pg.set_content(html);pg.add_style_tag(content=Path('ui/style.css').read_text());pg.evaluate("()=>{window.fetch=async (url,opts)=>{const d=JSON.parse(opts.body);const v=await localApi(d.action,d.payload);return {json:async()=>v}}}");pg.add_script_tag(content=Path('ui/app.js').read_text());pg.locator('.media-card').first.wait_for();assert 'Ожидаю продолжения' not in pg.locator('#sidebar').inner_text();pg.locator('.media-card').click();pg.locator('.modal [name=status]').select_option('watched');pg.get_by_text('2/2 серий просмотрено').wait_for();pg.locator('.modal .close').click();pg.locator('[title=Уведомления]').click();pg.locator('#checkNow').click();pg.get_by_text('Новая серия',exact=True).wait_for();assert 'Проверено: 1' in pg.locator('#checkReport').inner_text();pg.locator('.modal .close').click();pg.locator('#sidebar .nav').filter(has_text='Настройки').click();assert pg.locator('.test-network[data-provider=Jikan]').count()==0;pg.locator('[name=public_proxy_provider]').select_option('TMDB');pg.locator('#findPublicProxy').click();pg.get_by_text('http://8.8.8.8:8080 · 42 ms · Активирован').wait_for();pg.locator('#clearPublicProxy').click();pg.get_by_text('Отключён',exact=True).wait_for();pg.get_by_role('button',name='Добавить',exact=True).click();pg.locator('.modal [name=kind]').select_option('anime');assert pg.locator('.modal [name=provider] option').count()==1;assert pg.locator('.modal [name=provider]').input_value()=='shiki';assert not errors,errors;print('2.9 UI: completed progress, notification refresh, proxy controls and Shikimori selection passed');b.close()
if __name__=='__main__':main()
