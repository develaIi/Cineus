import tempfile, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
from core import Store,new_item
from cineus import dispatch

def main():
    with tempfile.TemporaryDirectory() as td:
        s=Store(Path(td));s.set('auto_updates',False)
        for name,country,cast,director in [('Interstellar','US','Matthew McConaughey','Christopher Nolan'),('Forrest Gump','US','Tom Hanks','Robert Zemeckis'),('Another','RU','Иван Иванов','Другой Режиссёр')]:
            x=new_item();x.update(title=name,countries=[country],cast=[cast],director=[director]);s.save(x)
        s.db.close()
        def call(action,payload):
            q=Store(Path(td))
            try:return {'ok':True,'data':dispatch(q,action,payload)}
            finally:q.db.close()
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage']);pg=b.new_page(viewport={'width':1360,'height':900});pg.set_default_timeout(5000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
            html=Path('ui/index.html').read_text().replace('__TOKEN__','test').replace('<link rel="stylesheet" href="/style.css">','').replace('<script src="/app.js"></script>','')
            pg.expose_function('localApi',call);pg.set_content(html);pg.add_style_tag(content=Path('ui/style.css').read_text());pg.evaluate("()=>{window.fetch=async (url,opts)=>{const d=JSON.parse(opts.body);const v=await localApi(d.action,d.payload);return {json:async()=>v}}}");pg.add_script_tag(content=Path('ui/app.js').read_text());pg.locator('.media-card').first.wait_for()
            pg.get_by_role('button',name='Фильтры',exact=True).click();assert pg.locator('.region-flag').count()==5;assert pg.locator('.genre-grid').evaluate("e=>getComputedStyle(e).overflowY")=='visible';pg.locator('.region-choice').filter(has_text='США и Канада').click();assert pg.locator('[name=region][value=NA]').is_checked()
            pg.locator('[name=director]').fill('Нолан');pg.get_by_role('option',name='Christopher Nolan').wait_for();pg.keyboard.press('ArrowDown');pg.keyboard.press('Enter');assert pg.locator('[name=director]').input_value()=='Christopher Nolan';pg.get_by_role('button',name='Применить').click();assert pg.locator('.media-card').count()==1
            pg.get_by_role('button',name='Сбросить',exact=True).click();pg.get_by_role('button',name='Фильтры',exact=True).click();pg.locator('[name=actor]').fill('Том Хэнкс');pg.get_by_role('option',name='Tom Hanks').wait_for();pg.wait_for_timeout(350);pg.get_by_role('option',name='Tom Hanks').click();pg.get_by_role('button',name='Применить').click();assert pg.locator('.media-card').count()==1;assert 'Forrest Gump' in pg.locator('.media-card').inner_text()
            pg.get_by_role('button',name='Добавить',exact=True).click();pg.locator('select[name=kind]').select_option('anime');pg.locator('select[name=provider]').select_option('shiki');assert pg.locator('select[name=provider]').input_value()=='shiki';pg.locator('select[name=kind]').select_option('movie');assert pg.locator('select[name=provider]').input_value()=='auto';assert not errors,errors;print('2.3 UI: flags, genre overflow, Russian suggestions, selection, filtering, anime source selection passed');b.close()
if __name__=='__main__':main()
