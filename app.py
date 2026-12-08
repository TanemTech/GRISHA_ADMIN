import os, sqlite3, secrets, hashlib, hmac, time, json, re
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv('GRISHA_DATA', str(ROOT/'data'))).resolve()
if DATA == ROOT/'static' or (ROOT/'static') in DATA.parents: raise RuntimeError('Private data must not be under static')
os.umask(0o077)
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
MEDIA = DATA/'media'; MEDIA.mkdir(mode=0o700, exist_ok=True)
DB = DATA/'journal.sqlite3'
PROD = os.getenv('GRISHA_PRODUCTION') == '1'
PASSWORD = os.getenv('GRISHA_PASSWORD', '')
if PROD and len(PASSWORD) < 16: raise RuntimeError('Set GRISHA_PASSWORD (at least 16 characters)')
SALT = secrets.token_bytes(16)
PW_HASH = hashlib.scrypt(PASSWORD.encode(), salt=SALT, n=16384,r=8,p=1) if PASSWORD else b''
DEMO = os.getenv('GRISHA_DEMO', '0' if PROD else '1') == '1'
COOKIE = 'grisha_session'
CATEGORIES = ['Бизнес','Продукт','Мысли','Жизнь','Цели']
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')

@contextmanager
def db():
    c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        yield c; c.commit()
    finally: c.close()

with db() as c:
    c.executescript('''CREATE TABLE IF NOT EXISTS posts(id TEXT PRIMARY KEY,title TEXT NOT NULL,category TEXT NOT NULL,summary TEXT NOT NULL,body TEXT NOT NULL,cover TEXT NOT NULL,created TEXT NOT NULL,private INTEGER NOT NULL CHECK(private IN(0,1)),views INTEGER NOT NULL DEFAULT 0,demo INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS media(id TEXT PRIMARY KEY,post_id TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,name TEXT NOT NULL,mime TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,csrf TEXT NOT NULL,expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS attempts(client TEXT PRIMARY KEY,count INTEGER NOT NULL,until INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY,value TEXT NOT NULL);''')
    if DEMO and not c.execute("SELECT 1 FROM config WHERE key='seeded'").fetchone():
        rows=[('new-chapter','Новая глава','Бизнес','Почему я меняю приоритеты и на что делаю ставку в ближайшие месяцы.','Последние месяцы сильно изменили мой взгляд на развитие компании и свою роль в ней.\n\nЯ понял, что масштаб — это не просто рост, а система, которая работает без моего постоянного участия.\n\nВ этой записи фиксирую ключевые решения, приоритеты и план на ближайший период.','architecture','2026-12-07'),('freedom','Цена свободы','Мысли','Что я понял о выборе, ответственности и настоящей независимости.','Демонстрационная запись для проверки дизайна.','mountains','2026-12-03'),('rhythm','Смена ритма','Жизнь','Почему иногда лучший план — остановиться и пересобраться.','Демонстрационная запись для проверки дизайна.','road','2026-11-29')]
        c.executemany('INSERT OR IGNORE INTO posts(id,title,category,summary,body,cover,created,private,demo) VALUES(?,?,?,?,?,?,?,0,1)',rows)
        c.execute("INSERT INTO config VALUES('seeded','1')")
    if not DEMO: c.execute('DELETE FROM posts WHERE demo=1')
    c.execute('DELETE FROM sessions')  # single worker; restarting invalidates old sessions

@app.middleware('http')
async def headers(request,call_next):
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; media-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    if not request.url.path.startswith('/static/'): response.headers['Cache-Control']='no-store'
    if PROD: response.headers['Strict-Transport-Security']='max-age=31536000'
    return response

def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def session(r):
    token=r.cookies.get(COOKIE,'')
    if not token or len(token)>128: return None
    with db() as c: return c.execute('SELECT * FROM sessions WHERE token=? AND expires>?',(digest(token),int(time.time()))).fetchone()
def require(r,write=False):
    s=session(r)
    if not s: raise HTTPException(401,'Требуется авторизация')
    if write and not hmac.compare_digest(s['csrf'],r.headers.get('x-csrf-token','')): raise HTTPException(403,'Недействительный CSRF-токен')
    return s

def safe_post(row,body=False):
    p={k:row[k] for k in ('id','title','category','summary','cover','created','private','views','demo')}
    if body:
        p['body']=row['body']
        with db() as c: p['media']=[dict(x) for x in c.execute('SELECT id,name,mime FROM media WHERE post_id=?',(row['id'],))]
    return p

@app.get('/')
def index(): return FileResponse(ROOT/'static'/'index.html')
@app.get('/api/contact')
def contact():
    telegram=os.getenv('GRISHA_TELEGRAM',''); email=os.getenv('GRISHA_EMAIL','')
    return {'telegram':telegram if re.fullmatch(r'https://t\.me/[A-Za-z0-9_]+',telegram) else '', 'email':email if re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email) else ''}
@app.get('/api/session')
def status(r:Request):
    s=session(r); return {'authenticated':bool(s),'csrf':s['csrf'] if s else None,'configured':bool(PW_HASH)}
@app.post('/api/login')
async def login(r:Request):
    if not PW_HASH: raise HTTPException(503,'Пароль администратора не настроен')
    if not r.headers.get('content-type','').startswith('application/json'): raise HTTPException(415)
    if r.headers.get('sec-fetch-site') == 'cross-site': raise HTTPException(403)
    origin=r.headers.get('origin')
    if origin and origin!=os.getenv('GRISHA_ORIGIN',str(r.base_url).rstrip('/')): raise HTTPException(403)
    key=r.client.host if r.client else 'unknown'; now=int(time.time())
    with db() as c:
        a=c.execute('SELECT * FROM attempts WHERE client=?',(key,)).fetchone()
        if a and a['until']>now and a['count']>=5: raise HTTPException(429,'Слишком много попыток. Повторите через 15 минут.')
        count=a['count']+1 if a and a['until']>now else 1
        c.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)',(key,count,now+900))
    try: data=await r.json()
    except (ValueError,TypeError): raise HTTPException(400,'Недопустимый JSON')
    password=data.get('password','') if isinstance(data,dict) else ''
    valid=isinstance(password,str) and len(password)<=1024 and hmac.compare_digest(hashlib.scrypt(password.encode(),salt=SALT,n=16384,r=8,p=1),PW_HASH)
    if not valid: raise HTTPException(401,'Неверный пароль')
    token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
    with db() as c:
        c.execute('DELETE FROM attempts WHERE client=?',(key,)); c.execute('DELETE FROM sessions WHERE expires<?',(now,)); c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),csrf,now+43200))
    response=JSONResponse({'authenticated':True,'csrf':csrf}); response.set_cookie(COOKIE,token,max_age=43200,httponly=True,secure=PROD,samesite='strict',path='/'); return response
@app.post('/api/logout')
def logout(r:Request):
    s=require(r,True)
    with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(s['token'],))
    response=JSONResponse({'ok':True}); response.delete_cookie(COOKIE,path='/',secure=PROD,httponly=True,samesite='strict'); return response
@app.get('/api/posts')
def posts(r:Request, scope:str='public'):
    if scope not in ('public','private','all'): raise HTTPException(400)
    if scope!='public': require(r)
    condition={'public':'WHERE private=0','private':'WHERE private=1','all':''}[scope]
    with db() as c: rows=c.execute('SELECT * FROM posts '+condition+' ORDER BY created DESC,id DESC').fetchall()
    return [safe_post(row) for row in rows]
@app.get('/api/posts/{pid}')
def post(pid:str,r:Request):
    with db() as c: row=c.execute('SELECT * FROM posts WHERE id=?',(pid,)).fetchone()
    if not row or (row['private'] and not session(r)): raise HTTPException(404)
    if not row['private'] and not row['demo'] and not session(r):
        with db() as c:
            c.execute('UPDATE posts SET views=views+1 WHERE id=? AND private=0',(pid,))
            row=c.execute('SELECT * FROM posts WHERE id=? AND private=0',(pid,)).fetchone()
        if not row: raise HTTPException(404)
    return safe_post(row,True)
@app.post('/api/posts')
async def save(r:Request):
    require(r,True); data=await r.json()
    if not isinstance(data,dict): raise HTTPException(400,'Недопустимый формат')
    if 'private' in data and not isinstance(data['private'],bool): raise HTTPException(400,'Укажите доступ к записи')
    def field(key,maxlen,default=''):
        v=data.get(key,default)
        if not isinstance(v,str) or len(v)>maxlen: raise HTTPException(400,'Недопустимое поле: '+key)
        return v.strip()
    pid=field('id',80) or secrets.token_hex(12); title=field('title',180); category=field('category',30); summary=field('summary',500); body=field('body',100000); cover=field('cover',80); created=field('created',10) or datetime.now(timezone.utc).date().isoformat(); private=int(data.get('private',True))
    if not title or category not in CATEGORIES or not re.fullmatch(r'[a-zA-Z0-9-]+',pid): raise HTTPException(400,'Проверьте заголовок и категорию')
    try: datetime.strptime(created,'%Y-%m-%d')
    except ValueError: raise HTTPException(400,'Неверная дата')
    with db() as c:
        if cover not in ('','architecture','mountains','road','tanem','research','lab') and not c.execute('SELECT 1 FROM media WHERE id=? AND post_id=? AND mime LIKE ?', (cover,pid,'image/%')).fetchone(): raise HTTPException(400,'Недопустимая обложка')
        if data.get('id') and not c.execute('SELECT 1 FROM posts WHERE id=?',(pid,)).fetchone(): raise HTTPException(404)
        c.execute('''INSERT INTO posts(id,title,category,summary,body,cover,created,private,demo) VALUES(?,?,?,?,?,?,?,?,0) ON CONFLICT(id) DO UPDATE SET title=excluded.title,category=excluded.category,summary=excluded.summary,body=excluded.body,cover=excluded.cover,created=excluded.created,private=excluded.private,demo=0''',(pid,title,category,summary,body,cover,created,private))
    return {'id':pid}
@app.delete('/api/posts/{pid}')
def delete(pid:str,r:Request):
    require(r,True)
    with db() as c:
        ids=[x['id'] for x in c.execute('SELECT id FROM media WHERE post_id=?',(pid,))]; c.execute('DELETE FROM posts WHERE id=?',(pid,))
    for mid in ids: (MEDIA/mid).unlink(missing_ok=True)
    return {'ok':True}
@app.post('/api/posts/{pid}/media')
async def upload(pid:str,r:Request,file:UploadFile=File(...)):
    require(r,True)
    with db() as c:
        if not c.execute('SELECT 1 FROM posts WHERE id=?',(pid,)).fetchone(): raise HTTPException(404)
    content=await file.read(25*1024*1024+1)
    if len(content)>25*1024*1024: raise HTTPException(413,'Максимум 25 МБ')
    name=Path(file.filename or 'file').name[:180]; mime='application/octet-stream'
    if Path(name).suffix.lower() in ('.jpg','.jpeg','.png','.webp','.gif'):
        import io
        try:
            with Image.open(io.BytesIO(content)) as im:
                fmt=im.format; im.verify()
            mime={'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp','GIF':'image/gif'}[fmt]
        except Exception: raise HTTPException(400,'Недопустимое изображение')
    elif Path(name).suffix.lower() in ('.mp4','.webm'):
        mime='video/mp4' if name.lower().endswith('.mp4') else 'video/webm'
    mid=secrets.token_hex(16); (MEDIA/mid).write_bytes(content)
    try:
        with db() as c: c.execute('INSERT INTO media VALUES(?,?,?,?)',(mid,pid,name,mime))
    except Exception:
        (MEDIA/mid).unlink(missing_ok=True); raise
    return {'id':mid,'name':name,'mime':mime}
@app.get('/api/media/{mid}')
def media(mid:str,r:Request):
    with db() as c: row=c.execute('SELECT media.*,posts.private FROM media JOIN posts ON posts.id=media.post_id WHERE media.id=?',(mid,)).fetchone()
    if not row or (row['private'] and not session(r)): raise HTTPException(404)
    path=MEDIA/mid
    if not path.is_file(): raise HTTPException(404)
    inline=row['mime'].startswith(('image/','video/'))
    return FileResponse(path,media_type=row['mime'],filename=row['name'],content_disposition_type='inline' if inline else 'attachment')
