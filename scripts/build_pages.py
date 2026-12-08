"""Build the public journal. No server databases, drafts or private materials are read."""
import argparse
import datetime as dt
import html
import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {"thoughts": "Мысли", "plans": "Планы", "decisions": "Решения", "results": "Результаты", "projects": "Проекты"}
DESCRIPTIONS = {"thoughts": "Наблюдения и собственные мысли.", "plans": "Цели и направления движения.", "decisions": "Выбор и причины решений.", "results": "Этапы, результаты и выводы."}
MONTHS = "янв фев мар апр май июн июл авг сен окт ноя дек".split()
ICONS = {
    "search": '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4 4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
    "moon": '<path d="M20.5 15.1A8.8 8.8 0 0 1 8.9 3.5 9 9 0 1 0 20.5 15.1Z"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>'
}
def esc(value):
    return html.escape(str(value), quote=True)

def icon(name, cls=""):
    return f'<svg class="{cls}" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'

def checked_text(value, key, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f"Invalid {key}")
    return value.strip()

def asset_name(value, content):
    name = checked_text(value, "attachment", 180, True)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or not (content / "uploads" / name).is_file():
        raise ValueError(f"Invalid or missing upload: {name}")
    if Path(name).suffix.lower() not in {".jpg",".jpeg",".png",".webp",".gif",".avif",".pdf",".txt",".mp4",".webm",".zip"}:
        raise ValueError(f"Unsupported attachment: {name}")
    if (content / "uploads" / name).is_symlink():
        raise ValueError("Symlink upload not permitted")
    return name

def load(content):
    settings = json.loads((content / "site.json").read_text(encoding="utf-8"))
    settings = {k: checked_text(settings.get(k, ""), k, 300, k == "name") for k in ("name","description","email","telegram")}
    if settings["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",settings["email"]): raise ValueError("Invalid email")
    if settings["telegram"] and not re.fullmatch(r"https://t\.me/[A-Za-z0-9_]+",settings["telegram"]): raise ValueError("Invalid Telegram")
    posts=[]
    for path in sorted((content / "posts").glob("*.json")):
        if path.is_symlink(): raise ValueError("Symlink post not permitted")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}",path.stem): raise ValueError(f"Invalid slug: {path.name}")
        raw=json.loads(path.read_text(encoding="utf-8"))
        if raw.get("visibility")!="public" or raw.get("private") or raw.get("demo") or raw.get("draft"):
            raise ValueError(f"Only explicitly public, non-demo entries are allowed: {path.name}")
        p={k:checked_text(raw.get(k,""),k,n,k in ("title","date","category","body")) for k,n in (("title",180),("date",10),("category",30),("summary",500),("body",100000))}
        if p["category"] not in CATEGORIES: raise ValueError("Invalid category")
        if dt.date.fromisoformat(p["date"]).isoformat()!=p["date"]: raise ValueError("Invalid date")
        p["slug"]=path.stem
        media=raw.get("attachments",[])
        if not isinstance(media,list): raise ValueError("Invalid attachments")
        p["attachments"]=[asset_name(v,content) for v in media]
        if raw.get("cover"): p["cover"]=asset_name(raw["cover"],content)
        else: p["cover"]=""
        if p["cover"] and Path(p["cover"]).suffix.lower() not in {".jpg",".jpeg",".png",".webp",".gif",".avif"}: raise ValueError("Cover must be an image")
        posts.append(p)
    return settings, sorted(posts,key=lambda p:(p["date"],p["slug"]),reverse=True)

def human_date(s):
    d=dt.date.fromisoformat(s)
    return f"{d.day} {MONTHS[d.month-1]} {d.year}"

def header(settings, page, pre):
    links=[("index.html","Главная","home"),("journal.html","Журнал","journal"),("projects.html","Проекты","projects"),("archive.html","Архив","archive")]
    nav="".join(f'<a href="{pre}{url}"'+(' aria-current="page"' if page==key else '')+f'>{label}</a>' for url,label,key in links)
    return f'''<a class="skip" href="#main">К содержанию</a><header class="site-header"><div class="wrap header-inner">
<a class="brand" href="{pre}index.html"><span class="brand-dot" aria-hidden="true"></span>{esc(settings["name"])}</a>
<nav class="nav" id="navigation" aria-label="Основная навигация">{nav}</nav><div class="controls">
<a class="icon-btn" href="{pre}journal.html#search" aria-label="Поиск" title="Поиск">{icon("search")}</a>
<button class="icon-btn theme-switch" data-theme-toggle type="button" aria-label="Переключить тему">{icon("sun","sun")}{icon("moon","moon")}</button>
<button class="icon-btn menu-toggle" data-menu-toggle type="button" aria-expanded="false" aria-controls="navigation" aria-label="Открыть меню">{icon("menu")}</button></div></div></header>'''

def footer(settings,pre):
    links=[f'<a href="{pre}archive.html">Архив</a>']
    if settings["telegram"]: links.append(f'<a href="{esc(settings["telegram"])}" rel="noopener noreferrer">Telegram</a>')
    if settings["email"]: links.append(f'<a href="mailto:{esc(settings["email"])}">Почта</a>')
    return f'<footer class="footer"><div class="wrap footer-inner"><span>{esc(settings["name"])} · Рабочий журнал</span><div class="footer-links">{"".join(links)}</div></div></footer>'

def page(settings,title,key,body,pre=""):
    return f'''<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="{esc(settings["description"])}"><meta name="color-scheme" content="light dark"><title>{esc(title)} · {esc(settings["name"])}</title><script src="{pre}static/theme.js"></script><link rel="stylesheet" href="{pre}static/style.css"><script defer src="{pre}static/app.js"></script></head><body>{header(settings,key,pre)}<main id="main" class="wrap">{body}</main>{footer(settings,pre)}</body></html>'''

def row(p, searchable=False, pre=""):
    attrs=""
    if searchable:
        attrs=f' data-entry data-category="{esc(p["category"])}" data-search="{esc(" ".join([p["title"],p["summary"],p["body"],p["date"],CATEGORIES[p["category"]]]))}"'
    return f'''<a class="entry" href="{pre}posts/{p["slug"]}.html"{attrs}><time datetime="{p["date"]}">{human_date(p["date"])}</time><div class="entry-content"><div class="entry-title">{esc(p["title"])}</div>{f'<p class="entry-desc">{esc(p["summary"])}</p>' if p["summary"] else ''}<span class="entry-tag">{CATEGORIES[p["category"]]}</span></div><span class="entry-arrow" aria-hidden="true">↗</span></a>'''

def empty(message="Записей пока нет."):
    return f'<p class="empty">{esc(message)}</p>'

def rows(posts, searchable=False):
    return '<div class="entry-list">'+ "".join(row(p,searchable) for p in posts)+'</div>' if posts else empty()

def section_head(title, link="", label=""):
    return f'<div class="section-head"><h2>{esc(title)}</h2>{f"""<a class="text-link" href="{link}">{label} →</a>""" if link else ""}</div>'

def home(posts):
    directions="".join(f'<a class="direction" href="journal.html?category={k}"><span class="direction-top"><span>{CATEGORIES[k]}</span><span aria-hidden="true">↗</span></span><small>{DESCRIPTIONS[k]}</small></a>' for k in DESCRIPTIONS)
    return f'''<section class="hero"><div><p class="eyebrow">Личный архив · Публичная часть</p><h1>Рабочий журнал.</h1><p class="lead">Я веду его для фиксации направлений, решений и хода работы.<br><strong>Только факты, этапы и выводы.</strong></p></div><div class="hero-aside"><p class="small-title">Назначение</p><p>Сформировать прозрачную историю движения: что я делал, почему принимал те или иные решения и к чему они приводили.</p></div></section>
<section class="section">{section_head("Последние записи","journal.html","Все записи")}{rows(posts[:5])}</section>
<section class="section">{section_head("Направления")}<div class="directions">{directions}</div></section>'''

def journal(posts):
    filters="".join(f'<button type="button" class="filter" data-filter="{k}" aria-pressed="{"true" if k=="all" else "false"}">{v}</button>' for k,v in {"all":"Все",**CATEGORIES}.items())
    return f'''<section class="page-head"><p class="eyebrow">Публикации</p><h1>Журнал</h1><p>Мысли, планы, решения и результаты в хронологическом порядке.</p></section><section class="section"><div class="search-wrap"><label for="search">Поиск по записям</label><input id="search" type="search" placeholder="Тема, дата или слово…" autocomplete="off"></div><div class="filters" aria-label="Категории">{filters}</div><p id="search-count" class="search-count" role="status"></p>{rows(posts,True)}<p class="empty" id="no-results" hidden>По запросу ничего не найдено.</p></section>'''

def projects(posts):
    return '<section class="page-head"><p class="eyebrow">Работа</p><h1>Проекты</h1><p>Записи о проектах и направлениях работы.</p></section><section class="section">'+rows([p for p in posts if p["category"]=="projects"])+'</section>'

def archive(posts):
    groups={}
    for p in posts: groups.setdefault(p["date"][:4],[]).append(p)
    listing="".join(f'<h2 class="archive-year">{year}</h2>{rows(items)}' for year,items in groups.items())
    return '<section class="page-head"><p class="eyebrow">Хронология</p><h1>Архив</h1><p>Все публичные записи по годам.</p></section><section class="section">'+(listing or empty())+'</section>'

def article(p):
    paragraphs="".join(f'<p>{esc(t)}</p>' for t in re.split(r"\n\s*\n",p["body"]) if t.strip())
    cover=f'<img src="../uploads/{quote(p["cover"])}" alt="" decoding="async">' if p["cover"] else ""
    attachments="".join(f'<a href="../uploads/{quote(a)}">{esc(a)}</a>' for a in p["attachments"])
    return f'<article class="article"><a class="back" href="../journal.html">← Все записи</a><p class="eyebrow">{CATEGORIES[p["category"]]}</p><h1>{esc(p["title"])}</h1><p class="article-meta"><time datetime="{p["date"]}">{human_date(p["date"])}</time></p>{cover}<div class="article-body">{paragraphs}</div>{f"""<div class="attachments"><h2>Материалы</h2>{attachments}</div>""" if attachments else ""}</article>'

def build(content=ROOT/"public_content", out=ROOT/"_site"):
    settings, posts=load(content)
    if out.exists(): shutil.rmtree(out)
    (out/"static").mkdir(parents=True)
    (out/"posts").mkdir()
    (out/"uploads").mkdir()
    for name in ("style.css","theme.js","app.js"):
        shutil.copyfile(ROOT/"public_ui"/name,out/"static"/name)
    for name,title,key,body in (("index.html","Главная","home",home(posts)),("journal.html","Журнал","journal",journal(posts)),("projects.html","Проекты","projects",projects(posts)),("archive.html","Архив","archive",archive(posts))):
        (out/name).write_text(page(settings,title,key,body),encoding="utf-8")
    uploads=set()
    for p in posts:
        (out/"posts"/(p["slug"]+".html")).write_text(page(settings,p["title"],"journal",article(p),"../"),encoding="utf-8")
        uploads.update(p["attachments"])
        if p["cover"]: uploads.add(p["cover"])
    for name in uploads: shutil.copyfile(content/"uploads"/name,out/"uploads"/name)
    (out/".nojekyll").touch()
    print(f"Built public journal: {len(posts)} approved public entries.")

if __name__=="__main__":
    build()
