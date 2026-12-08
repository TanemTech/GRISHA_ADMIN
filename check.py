"""Local acceptance test; temporary data only. Requires playwright and Chromium."""
import os, sys, tempfile, subprocess, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
from fastapi.testclient import TestClient
from PIL import Image
from io import BytesIO
ROOT=Path(__file__).resolve().parent
OUTPUT=Path(os.getenv('GRISHA_TEST_OUTPUT',str(ROOT/'test-output')));OUTPUT.mkdir(parents=True,exist_ok=True)
SCREENSHOTS=Path(os.getenv('GRISHA_SCREENSHOTS',str(ROOT/'screenshots')));SCREENSHOTS.mkdir(parents=True,exist_ok=True)
PASS='test-password-only-1234'
with tempfile.TemporaryDirectory() as td:
    os.environ.update(GRISHA_DATA=td,GRISHA_PASSWORD=PASS,GRISHA_DEMO='1')
    from app import app
    with TestClient(app) as public,TestClient(app) as owner:
        assert len(public.get('/api/posts').json())==3
        assert public.get('/api/posts?scope=private').status_code==401
        assert public.post('/api/posts',json={}).status_code==401
        assert owner.post('/api/login',json={'password':'wrong'}).status_code==401
        assert owner.post('/api/login',json={'password':PASS},headers={'Origin':'https://evil.example'}).status_code==403
        r=owner.post('/api/login',json={'password':PASS});assert r.status_code==200
        csrf={'X-CSRF-Token':r.json()['csrf']};assert 'httponly' in r.headers['set-cookie'].lower()
        assert owner.post('/api/posts',json={}).status_code==403
        payload={'title':'SECRET TEST','category':'Мысли','summary':'PRIVATE SUMMARY','body':'PRIVATE BODY','cover':'','created':'2026-12-08','private':True}
        r=owner.post('/api/posts',json=payload,headers=csrf);assert r.status_code==200,r.text
        pid=r.json()['id'];assert public.get('/api/posts/'+pid).status_code==404
        assert 'SECRET TEST' not in public.get('/api/posts').text
        assert owner.get('/api/posts/'+pid).json()['body']=='PRIVATE BODY'
        b=BytesIO();Image.new('RGB',(16,16),'red').save(b,'PNG')
        r=owner.post('/api/posts/'+pid+'/media',files={'file':('secret.png',b.getvalue(),'image/png')},headers=csrf);assert r.status_code==200,r.text
        mid=r.json()['id'];assert public.get('/api/media/'+mid).status_code==404
        assert owner.get('/api/media/'+mid).status_code==200
        assert owner.post('/api/posts/'+pid+'/media',files={'file':('bad.png',b'<html>test','image/png')},headers=csrf).status_code==400
        payload.update(id=pid,cover=mid,private=False);assert owner.post('/api/posts',json=payload,headers=csrf).status_code==200
        assert public.get('/api/posts/'+pid).status_code==200 and public.get('/api/media/'+mid).status_code==200
        payload['private']=True;assert owner.post('/api/posts',json=payload,headers=csrf).status_code==200
        assert public.get('/api/posts/'+pid).status_code==404 and public.get('/api/media/'+mid).status_code==404
        assert owner.post('/api/logout',headers=csrf).status_code==200
        assert owner.get('/api/posts/'+pid).status_code==404
        assert owner.get('/api/media/'+mid).status_code==404
        assert public.get('/api/posts').headers['cache-control']=='no-store'
        r=owner.post('/api/login',json={'password':PASS});csrf={'X-CSRF-Token':r.json()['csrf']}
        payload.pop('id');payload.pop('private');payload['cover']='';r=owner.post('/api/posts',json=payload,headers=csrf);assert r.status_code==200 and public.get('/api/posts/'+r.json()['id']).status_code==404
        assert 'script-src' in public.get('/').headers['content-security-policy']
        print('PASS 1: API, authentication, CSRF, public/private records, media ACL, upload validation, logout, headers')
    # Offline UI harness: no network or remote browser policy changes. Real server API
    # is invoked through TestClient, and static assets are embedded for screenshots.
    import base64, json
    static=ROOT/'static'; images={ '/static/'+x.name:'data:image/webp;base64,'+base64.b64encode(x.read_bytes()).decode() for x in static.glob('*.webp') }
    css=(static/'style.css').read_text()
    for key,val in images.items(): css=css.replace(key,val)
    html=(static/'index.html').read_text().replace('<link rel="stylesheet" href="/static/style.css">','<style>'+css+'</style>').replace('<script src="/static/app.js" defer></script>','')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),args=['--no-sandbox'])
        errors=[]
        for size,label in [({'width':1648,'height':928},'desktop'),({'width':390,'height':844},'mobile')]:
            with TestClient(app) as client:
                ctx=browser.new_context(viewport=size);page=ctx.new_page();page.set_default_timeout(5000);page.on('pageerror',lambda e: errors.append(str(e)))
                def bridge(source,url,opt):
                    opts={'headers':opt.get('headers',{})}
                    if opt.get('body') is not None: opts['content']=opt['body']
                    r=client.request(opt.get('method','GET'),url,**opts)
                    
                    if r.status_code>=400: print('UI API ERROR',url,r.status_code,r.text,flush=True)
                    return {'status':r.status_code,'data':r.text}
                page.expose_binding('__api',bridge)
                page.goto('about:blank');page.set_content(html)
                page.evaluate("""(images)=>{window.fetch=async (url,opt={})=>{const r=await window.__api(url,{method:opt.method||'GET',headers:Object.fromEntries(new Headers(opt.headers||{})),body:opt.body||null});return new Response(r.data,{status:r.status,headers:{'Content-Type':'application/json'}})}; const fix=()=>{document.querySelectorAll('img').forEach(img=>{const src=img.getAttribute('src');if(images[src])img.src=images[src]})};new MutationObserver(fix).observe(document.body,{childList:true,subtree:true});fix()}""",images)
                page.add_script_tag(content=(static/'app.js').read_text());page.wait_for_selector('.hero h1');page.wait_for_function("Array.from(document.images).every(i=>i.complete&&i.naturalWidth>0)");page.screenshot(path=str(SCREENSHOTS/('grisha-'+label+'.png')),full_page=False)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert page.locator('.card').count()==3
                page.get_by_role('link',name='Читать журнал').click();page.wait_for_selector('.filter');assert page.locator('.card').count()==3
                page.get_by_role('button',name='Мысли',exact=True).click();assert page.locator('.card').count()==1
                page.locator('.card h3').click();page.wait_for_selector('.article-body');assert page.locator('h1').inner_text()=='Цена свободы'
                page.evaluate("location.hash='archive'");page.wait_for_selector('#loginForm');page.screenshot(path=str(SCREENSHOTS/('grisha-'+label+'-archive.png')),full_page=False)
                page.locator('[name=password]').fill(PASS);page.get_by_role('button',name='Открыть').click();page.wait_for_selector('.page h1:text-is("Личный архив")');page.locator('main a[href="#admin"]').click();page.wait_for_selector('.admin-list');page.get_by_role('link',name='Новая запись').click();page.wait_for_selector('#editorForm');page.locator('[name=title]').fill('Browser test '+label);page.locator('[name=body]').fill('Private browser record');assert page.locator('[name=private]').is_checked();page.get_by_role('button',name='Сохранить').click();
                try: page.wait_for_selector('.admin-list')
                except Exception: print('EDITOR',page.locator('main').inner_text(),flush=True);raise
                assert page.get_by_text('Browser test '+label).count()==1
                page.get_by_role('button',name='Выйти').click();page.wait_for_selector('.hero h1');assert page.get_by_text('Browser test '+label).count()==0
                page.evaluate("location.hash='projects'");page.wait_for_selector('.project-list');assert page.locator('.project').count()==3
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                ctx.close()
        assert not errors,errors
        browser.close()
    print('PASS 2: offline Chromium UI + real TestClient API, desktop 1648x928 and mobile 390x844, navigation, filters, articles, login, private editor, logout, projects, no overflow or JS exceptions')
