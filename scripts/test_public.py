"""Two independent checks: current content and synthetic fixture; never publishes the fixture."""
import json
import tempfile
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
from build_pages import build, ROOT

class Links(HTMLParser):
    def __init__(self): super().__init__(); self.links=[]
    def handle_starttag(self,tag,attrs):
        for k,v in attrs:
            if k in ("href","src") and v: self.links.append(v)

def inspect(out):
    for p in out.rglob("*.html"):
        s=p.read_text(encoding="utf-8")
        assert 'lang="ru"' in s and 'name="viewport"' in s
        assert 'data-theme-toggle' in s and 'id="main"' in s
        assert 'data-menu-toggle' in s
        assert '/api/' not in s and 'type="password"' not in s
        parser=Links(); parser.feed(s)
        for link in parser.links:
            u=urlsplit(link)
            if u.scheme or u.netloc or not u.path: continue
            assert (p.parent/unquote(u.path)).is_file(), (p,link)
    assert not list(out.rglob("*.sqlite3")) and not list(out.rglob("*.py"))
    assert not list(out.rglob(".env"))
    css=(out/"static/style.css").read_text()
    assert "prefers-color-scheme" in css and "prefers-reduced-motion" in css and "max-width:600px" in css
    js=(out/"static/app.js").read_text()
    assert "localStorage" in js and "aria-pressed" in js

with tempfile.TemporaryDirectory() as d:
    base=Path(d); out=base/"current"
    build(ROOT/"public_content",out); inspect(out)
    print("PASS 1 — actual content, routes, assets, theme and public-only output.")
    content=base/"fixture"; (content/"posts").mkdir(parents=True); (content/"uploads").mkdir()
    (content/"site.json").write_text(json.dumps({"name":"Test","description":"Test"}))
    p={"visibility":"public","title":"<script>alert(1)</script>","date":"2026-01-02","category":"projects","body":"First\n\nSecond","summary":"Unique fixture","attachments":["test.txt"]}
    (content/"uploads"/"test.txt").write_text("public attachment")
    (content/"uploads"/"unreferenced.txt").write_text("not copied")
    file=content/"posts"/"test.json";file.write_text(json.dumps(p))
    out=base/"fixture-out"; build(content,out); inspect(out)
    article=(out/"posts/test.html").read_text()
    assert "&lt;script&gt;" in article and "<script>alert(1)</script>" not in article
    assert "First</p><p>Second" in article
    assert "Unique fixture" in (out/"projects.html").read_text()
    assert "2026" in (out/"archive.html").read_text()
    assert (out/"uploads/test.txt").is_file() and not (out/"uploads/unreferenced.txt").exists()
    for key,value in (("visibility","private"),("draft",True),("demo",True),("private",True)):
        file.write_text(json.dumps({**p,key:value}))
        try: build(content,out)
        except ValueError: pass
        else: raise AssertionError(f"Blocked content accepted: {key}")
    print("PASS 2 — publishing, escaping, category/archive, attachments, rejection of private/draft/demo.")
