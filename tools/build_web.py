"""Membangun versi web Kinetra (situs statis) ke folder keluaran, siap diunggah ke GitHub Pages (gratis).

    python tools/build_web.py            # keluaran: site/
    python tools/build_web.py hasil/     # folder lain

Situs berisi halaman yang sama dengan versi laptop (static/), ditambah web/engine.js (MediaPipe JS + Pyodide)
dan kode Python penilaian yang sama persis dengan versi laptop (py/).
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site"
PY_MODULES = ["evaluator", "session", "mirror", "paint", "balok", "koin", "grasp", "rom_norms", "gestures", "reporting", "tracker"]

if OUT.exists():
    shutil.rmtree(OUT)
shutil.copytree(ROOT / "static", OUT / "static")
(OUT / "web").mkdir()
for f in ("engine.js", "webnet.js"):
    shutil.copy(ROOT / "web" / f, OUT / "web" / f)
(OUT / "py").mkdir()
files = []
for m in PY_MODULES:
    shutil.copy(ROOT / f"{m}.py", OUT / "py" / f"{m}.py")
    files.append(f"{m}.py")
shutil.copy(ROOT / "web" / "intro.jpg", OUT / "intro.jpg")
shutil.copy(ROOT / "web" / "intro.html", OUT / "index.html")
shutil.copy(ROOT / "web" / "webengine.py", OUT / "py" / "webengine.py")
files.append("webengine.py")
shutil.copy(ROOT / "config.json", OUT / "py" / "config.json")
(OUT / "py" / "files.json").write_text(json.dumps(files), encoding="utf-8")
(OUT / ".nojekyll").write_text("")

NET = '<script src="/static/js/net.js"></script>'
WEBNET = '<script src="web/engine.js"></script>\n<script src="web/webnet.js"></script>'
PIXEL = "data:image/gif;base64,R0lGODlhAQABAAAAACwAAAAAAQABAAA="


def fix(text):
    return text.replace('"/static/', '"static/').replace("'/static/", "'static/")


for page, name in (("index.html", "app.html"), ("phone.html", "phone.html"), ("report.html", "report.html")):
    t = (ROOT / "static" / page).read_text(encoding="utf-8")
    t = t.replace(NET, WEBNET if page != "report.html" else '<script src="web/webnet.js"></script>')
    if page == "report.html":
        t = t.replace('<script src="/static/js/common.js"></script>', '<script src="web/webnet.js"></script>\n<script src="/static/js/common.js"></script>', 1)
    t = fix(t)
    t = t.replace('href="/report"', 'href="report.html"').replace('href="/"', 'href="app.html"')
    t = t.replace('href="/api/sessions.csv"', 'href="#csv"')
    t = t.replace('src="/frame"', f'src="{PIXEL}"')
    (OUT / name).write_text(t, encoding="utf-8")

for js in (OUT / "static" / "js").glob("*.js"):
    t = fix(js.read_text(encoding="utf-8"))
    t = t.replace('href="/report"', 'href="report.html"')
    t = t.replace('"HP dan laptop harus di jaringan yang sama. " + (i.https\n        ? "Di HP pilih Lanjutkan jika muncul peringatan sertifikat (HTTPS buatan sendiri), lalu ketuk Mode VR."\n        : "Giroskop HP butuh HTTPS: jalankan server dengan python server.py --https. Tanpa itu, mode VR tetap jalan dengan geser jari.")',
                  '"Buka tautan ini di HP (HP dan laptop boleh beda jaringan, keduanya butuh internet), lalu ketuk Mode VR."')
    js.write_text(t, encoding="utf-8")
print("Selesai:", OUT)
