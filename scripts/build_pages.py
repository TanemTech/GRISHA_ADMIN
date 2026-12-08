"""Build a read-only public preview. Never copy the database, private files or server secrets."""
import ast
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '_site'
if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir()
(OUT / 'static').mkdir()
for path in (ROOT / 'static').glob('*.webp'):
    shutil.copyfile(path, OUT / 'static' / path.name)

source = ast.parse((ROOT / 'app.py').read_text(encoding='utf-8'))
rows = next(ast.literal_eval(n.value) for n in ast.walk(source)
            if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'rows' for t in n.targets)
            and isinstance(n.value, ast.List))
posts = [dict(zip(('id','title','category','summary','body','cover','created'), row),
              private=False, views=0, demo=True, media=[]) for row in rows]
posts.sort(key=lambda p: p['created'], reverse=True)
js = (ROOT / 'static' / 'app.js').read_text(encoding='utf-8').replace('/static/', './static/')
start = js.index('async function api(')
end = js.index('\nfunction menu(', start)
api = '''const demoPosts = ''' + json.dumps(posts, ensure_ascii=False) + ''';
async function api(url,opt={}) {
  if ((opt.method || 'GET') !== 'GET') throw Error('Предпросмотр: редактирование и вход недоступны.');
  if (url === '/session') return {authenticated:false,configured:false,csrf:null};
  if (url === '/contact') return {telegram:'',email:''};
  if (url === '/posts') return demoPosts.map(({body,media,...p}) => p);
  if (url.startsWith('/posts/')) {const p=demoPosts.find(p=>p.id===decodeURIComponent(url.slice(7)));if(p)return p;}
  throw Error('Запись недоступна в публичном предпросмотре.');
}'''
js = js[:start] + api + js[end:]
js = js.replace('Эта запись доступна только<br>после ввода пароля.', 'Закрытый архив доступен только<br>на защищённом сервере.')
js = js.replace('<input required name="password"', '<input disabled name="password"')
js = js.replace('<button class="pill" type="submit">Открыть</button>', '<button disabled class="pill" type="submit">Открыть</button>')
js = js.replace('Пароль администратора не настроен.', 'Это публичный предпросмотр. Не вводите личные данные.')
(OUT / 'static' / 'app.js').write_text(js, encoding='utf-8')
css = (ROOT / 'static' / 'style.css').read_text(encoding='utf-8').replace('/static/', './')
(OUT / 'static' / 'style.css').write_text(css, encoding='utf-8')
html = (ROOT / 'static' / 'index.html').read_text(encoding='utf-8').replace('/static/', './static/')
(OUT / 'index.html').write_text(html, encoding='utf-8')
(OUT / '.nojekyll').touch()
assert len(posts) == 3 and all(not p['private'] and p['demo'] for p in posts)
assert 'fetch(\'/api' not in js and 'disabled name="password"' in js
assert not any(p.suffix in {'.py','.sqlite3','.env'} for p in OUT.rglob('*'))
print('Read-only Pages preview built successfully.')
