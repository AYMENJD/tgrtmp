"""One page with every idea in every palette, to choose from. It is not a part of the docs.

python docs/studio/gallery.py DIR
"""

import shutil
import sys
from pathlib import Path

from banner import MOVES, banner
from ideas import IDEAS
from palettes import PALETTES, style

FONT = Path(__file__).parents[1] / "theme/fonts/readex-pro.woff2"
PICKS = {"eyes": "My first pick", "rider": "My second pick", "play": "My third pick"}
CSS = """
@font-face{font-family:Readex;src:url(readex-pro.woff2);font-weight:160 700}
*{box-sizing:border-box}
:root{color-scheme:light;--page:#f4f4f1;--card:#fff;--text:#17171a;--soft:#62626b;--edge:#dfdfd9}
:root[data-theme=dark]{color-scheme:dark;--page:#101013;--card:#1a1a1f;--text:#f3f3f5;--soft:#a2a2ad;--edge:#2e2e36}
html{scroll-behavior:smooth;scroll-padding-top:96px}
body{margin:0;background:var(--page);color:var(--text);font:400 16px/1.6 Readex,system-ui,sans-serif}
main,.bar>div{max-width:1200px;margin:auto;padding:0 24px}
h1{font-size:clamp(30px,5vw,52px);line-height:1.1;letter-spacing:-.03em;margin:56px 0 12px;font-weight:600;text-wrap:balance}
header p{max-width:62ch;color:var(--soft);margin:0 0 28px}
.bar{position:sticky;top:0;z-index:5;background:var(--page);border-bottom:1px solid var(--edge)}
.bar>div{display:flex;gap:8px;align-items:center;padding-block:12px;overflow-x:auto}
button{font:500 14px Readex,system-ui,sans-serif;color:inherit;background:var(--card);border:1px solid var(--edge);border-radius:99px;padding:9px 14px;cursor:pointer;white-space:nowrap;display:flex;gap:9px;align-items:center}
button:focus-visible,a:focus-visible{outline:3px solid #2aabee;outline-offset:2px}
button[aria-pressed=true]{background:var(--text);color:var(--page);border-color:var(--text)}
.swatch{display:flex}.swatch i{width:14px;height:14px;border-radius:50%;margin-left:-4px;border:1px solid #8884}.swatch i:first-child{margin:0}
#theme{margin-left:auto}
.about{color:var(--soft);margin:20px 0 0}
.all{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px;margin:20px 0 72px;padding:0;list-style:none}
.all a{display:block;color:inherit;text-decoration:none;background:var(--card);border:1px solid var(--edge);border-radius:20px;overflow:hidden}
.all .on{padding:18px;border-radius:0}.all svg{width:100%;height:78px}
.all b{display:block;font-weight:500;padding:10px 14px;font-size:14px}
.on{background:var(--ground);border-radius:20px;display:grid;place-items:center}
svg{display:block}
section{margin:0 0 88px}
.head{display:flex;gap:16px;align-items:end;justify-content:space-between;flex-wrap:wrap;margin-bottom:18px}
h2{font-size:28px;line-height:1.2;letter-spacing:-.02em;margin:0;font-weight:600;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h2 small{font-size:13px;font-weight:500;letter-spacing:0;background:var(--text);color:var(--page);padding:4px 11px;border-radius:99px}
.head p{margin:8px 0 0;max-width:66ch;color:var(--soft)}
.banner svg{width:100%;height:auto}
.logos{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}
.logos .on{padding:34px;border:1px solid var(--edge)}.logos svg{width:100%;height:150px}
.uses{display:grid;grid-template-columns:auto 1fr 1fr;gap:14px;margin-top:14px}
.icons{display:flex;gap:16px;align-items:end;background:var(--card);border:1px solid var(--edge);border-radius:20px;padding:20px}
.icon{background:var(--ground);display:grid;place-items:center;flex:none}
.icon svg{width:74%;height:74%}
.mock{background:var(--card);border:1px solid var(--edge);border-radius:20px;padding:20px;display:flex;gap:14px;align-items:center;min-width:0}
.mock>div:last-child{min-width:0}.mock b{font-weight:600;display:block}.mock span{color:var(--soft);font-size:14px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tab{align-self:center;background:var(--page);border-radius:12px;padding:10px 14px;display:flex;gap:10px;align-items:center;font-size:13px;width:100%;overflow:hidden;white-space:nowrap}
#chosen{position:fixed;inset:auto 0 20px;margin:auto;width:max-content;max-width:calc(100% - 32px);background:#17171a;color:#fff;border-radius:20px;padding:12px 14px 12px 22px;display:flex;gap:16px;align-items:center;box-shadow:0 12px 40px #0005;border:1px solid #ffffff2e}
#chosen[hidden]{display:none}#chosen button{background:#fff;color:#17171a;border:0}
@media(max-width:860px){.uses,.logos{grid-template-columns:1fr}.logos svg{height:110px}.icons{overflow:hidden}}
"""
JS = """
const root=document.documentElement,names=%s,about=%s;let chosen=null;
const read=k=>{try{return localStorage.getItem(k)}catch{return null}},keep=(k,v)=>{try{localStorage.setItem(k,v)}catch{}};
function show(){const box=document.querySelector('#chosen');box.hidden=!chosen;if(chosen)box.querySelector('span').textContent=`${chosen} in ${names[root.dataset.palette]}`}
function paint(p){root.dataset.palette=p;keep('palette',p);document.querySelectorAll('[data-p]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.p===p));document.querySelector('.about').textContent=about[p];show()}
function theme(t){root.dataset.theme=t;keep('theme',t);document.querySelector('#theme').textContent=t==='dark'?'Light page':'Dark page'}
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;
if(b.dataset.p)paint(b.dataset.p);
if(b.id==='theme')theme(root.dataset.theme==='dark'?'light':'dark');
if(b.dataset.pick){chosen=b.dataset.pick;document.querySelectorAll('[data-pick]').forEach(x=>{x.setAttribute('aria-pressed',x===b);x.textContent=x===b?'Chosen':'Choose'});show()}
if(b.id==='copy'){const t=document.querySelector('#chosen span').textContent;try{await navigator.clipboard.writeText(t);b.textContent='Copied'}catch{b.textContent='Tell me this'}setTimeout(()=>b.textContent='Copy',1500)}});
paint(names[read('palette')]?read('palette'):'violet');theme(read('theme')||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'));
"""


def svg(draw, view, label=""):
    label = f' role="img" aria-label="{label}"' if label else ' aria-hidden="true"'
    return f'<svg viewBox="{view}"{label}>{draw()}</svg>'


def section(number, key):
    title, text, logo, view, mark, mark_view = IDEAS[key]
    small = svg(mark, mark_view)

    def icon(size, radius):
        return f'<div class="icon brand" style="width:{size}px;height:{size}px;border-radius:{radius}">{small}</div>'

    pick = f"<small>{PICKS[key]}</small>" if key in PICKS else ""
    return f"""<section id="{key}"><div class="head"><div><h2>{number}. {title} {pick}</h2><p>{text}</p></div>
<button data-pick="{number}. {title}" aria-pressed="false">Choose</button></div>
<div class="banner brand b-{key}">{banner(key, IDEAS[key], f".b-{key}")}</div>
<div class="logos"><div class="on light">{svg(logo, view, "tgrtmp")}</div><div class="on dark">{svg(logo, view, "tgrtmp")}</div></div>
<div class="uses"><div class="icons">{icon(112, "27px")}{icon(64, "16px")}{icon(32, "8px")}{icon(16, "4px")}</div>
<div class="mock">{icon(54, "50%")}<div><b>tgrtmp</b><span>Version 0.7.0 is out</span></div></div>
<div class="mock"><div class="tab">{icon(16, "4px")}tgrtmp: livestreams on Telegram</div></div></div></section>"""


def page():
    colours = "".join(
        f"[data-palette={key}] .{ground}{{{style(p[ground])}}}"
        for key, p in PALETTES.items()
        for ground in ("light", "dark", "brand")
    )
    swatches = "".join(
        f'<button data-p="{key}"><span class="swatch">{"".join(f"""<i style="background:{c}"></i>""" for c in p["swatch"])}</span>{p["name"]}</button>'
        for key, p in PALETTES.items()
    )
    order = [*PICKS, *(key for key in IDEAS if key not in PICKS)]
    overview = "".join(
        f'<li><a href="#{key}"><div class="on brand">{svg(IDEAS[key][2], IDEAS[key][3])}</div><b>{n}. {IDEAS[key][0]}</b></a></li>'
        for n, key in enumerate(order, 1)
    )
    # Only the banners move
    moves = MOVES.replace("}.", "}\n.").replace("\n.", "\n.banner .")
    script = JS % (
        {k: p["name"] for k, p in PALETTES.items()},
        {k: p["text"] for k, p in PALETTES.items()},
    )
    return f"""<!doctype html><html lang="en" data-palette="violet"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Choose the logo of tgrtmp</title><style>{CSS}{colours}@media(prefers-reduced-motion:no-preference){{{moves}}}</style>
<main><header><h1>{len(IDEAS)} logos for tgrtmp</h1><p>Every one has the paper plane in it. Choose a design and a colour: they are separate, so any design works in any of the {len(PALETTES)} palettes below.</p></header></main>
<nav class="bar" aria-label="Colours"><div>{swatches}<button id="theme"></button></div></nav>
<main><p class="about"></p><ul class="all">{overview}</ul>{"".join(section(n, key) for n, key in enumerate(order, 1))}</main>
<div id="chosen" hidden><span></span><button id="copy">Copy</button></div><script>{script}</script></html>"""


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(FONT, folder)
    (folder / "index.html").write_text(page(), encoding="utf-8")
