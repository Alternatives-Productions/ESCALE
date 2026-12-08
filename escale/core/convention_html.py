"""THE PROTOCOL of a project (naming, statuses, folders) as a web page — one file, nothing to install.

:func:`render` turns the document made by ``convention_doc.build`` into a
single HTML page: its style and its few lines of script are inside it, and
it loads nothing from the internet, so it opens anywhere — from ESCALE's
cache, from a studio share, attached to a mail, printed.

The page is a **snapshot** of one project's names at the time it was made.
It explains how a rule is changed and what a change does, but changes
nothing by itself: the rules are edited in ESCALE (a web page cannot write
a project's settings).

:func:`write` saves the page; ``escale convention --html`` and the Settings
page both go through it. No Qt here.
"""

from __future__ import annotations

import html
import re
from datetime import date
from pathlib import Path

from escale.core import convention_doc

STATE_CLASS = {"editable": "s-edit", "locked": "s-lock", "fixed": "s-fix", "reference": "s-ref"}
_CODE = re.compile(r"`([^`]+)`")
_STRONG = re.compile(r"\*\*([^*]+)\*\*")
_EM = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_PIECE = re.compile(r"([A-Za-z0-9#$]+|[^A-Za-z0-9#$]+)")

CSS = """
:root{--bg:#1C1D21;--panel:#222327;--panel2:#292A2F;--line:rgba(255,255,255,.09);
--line2:rgba(255,255,255,.16);--ink:#ECEDEF;--mute:#A2A5AC;--faint:#8E9199;
--accent:#E0252C;--ok:#7DB58B;--amber:#CFAE6B;--blue:#86A3D6;--tok:#ECEDEF;--sep:#7A7D85;
--sans:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
--mono:"IBM Plex Mono",ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace}
@media (prefers-color-scheme:light){:root{--bg:#F6F6F4;--panel:#FFFFFF;--panel2:#EFEFEC;
--line:rgba(0,0,0,.10);--line2:rgba(0,0,0,.20);--ink:#1B1C1F;--mute:#55585F;--faint:#6B6E76;
--accent:#C81E25;--ok:#3F7D52;--amber:#8A6A1F;--blue:#3D5F9E;--tok:#1B1C1F;--sep:#8C8F96}}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:24px}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 var(--sans);
-webkit-font-smoothing:antialiased}
a{color:inherit}
code,.mono{font-family:var(--mono);font-size:.92em}
code{background:var(--panel2);padding:.08em .38em;border-radius:5px;white-space:nowrap}
.wrap{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}
nav{position:sticky;top:0;align-self:start;height:100vh;overflow:auto;padding:28px 18px;
border-right:1px solid var(--line);background:var(--panel)}
.brand{font-weight:700;letter-spacing:.14em;font-size:12px;color:var(--mute)}
.brand b{color:var(--accent)}
.proj{margin:6px 0 22px;font-size:17px;font-weight:700;line-height:1.25}
.proj small{display:block;font:500 12px var(--mono);color:var(--faint);margin-top:3px}
nav a{display:block;padding:6px 10px;margin:1px 0;border-radius:7px;text-decoration:none;
color:var(--mute);font-size:14px;border-left:3px solid transparent}
nav a:hover{color:var(--ink);background:var(--panel2)}
nav a.on{color:var(--ink);border-left-color:var(--accent);background:var(--panel2);
border-radius:0 7px 7px 0}
.legend{margin-top:26px;padding-top:18px;border-top:1px solid var(--line);font-size:12.5px;
color:var(--mute)}
.legend div{display:flex;gap:8px;align-items:baseline;margin:5px 0}
main{padding:56px 48px 96px;max-width:980px;width:100%}
.eyebrow{font:600 12px var(--sans);letter-spacing:.16em;color:var(--accent);
text-transform:uppercase}
h1{font-size:40px;line-height:1.1;margin:10px 0 14px;letter-spacing:-.01em}
.lead{font-size:17px;color:var(--mute);max-width:64ch;margin:0 0 22px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:8px}
.chip{font:500 12.5px var(--mono);padding:4px 10px;border:1px solid var(--line2);
border-radius:999px;color:var(--mute)}
.chip.hot{border-color:var(--accent);color:var(--ink)}
section{margin-top:64px}
h2{font-size:24px;margin:0 0 18px;padding-bottom:10px;border-bottom:1px solid var(--line);
display:flex;align-items:baseline;gap:12px}
h2 .n{font:500 13px var(--mono);color:var(--faint)}
p{margin:14px 0;max-width:72ch}
ul{margin:14px 0;padding-left:20px;max-width:72ch}
li{margin:7px 0}
.rule{background:var(--panel);border:1px solid var(--line);border-radius:12px;
padding:20px 22px;margin:18px 0}
.rule header{display:flex;justify-content:space-between;align-items:center;gap:12px;
margin-bottom:12px}
.rule h3{margin:0;font-size:13px;letter-spacing:.1em;text-transform:uppercase;
color:var(--mute);font-weight:600}
.pattern{font:600 21px/1.4 var(--mono);word-break:break-word;cursor:copy}
.pattern .t{color:var(--tok)}.pattern .s{color:var(--sep);font-weight:400}
.eg{margin-top:8px;font:14px var(--mono);color:var(--mute);word-break:break-all;cursor:copy}
.eg::before{content:"e.g. ";color:var(--faint);font-family:var(--sans)}
.words{display:grid;grid-template-columns:max-content 1fr;gap:6px 18px;margin:16px 0 0;
padding-top:14px;border-top:1px solid var(--line);font-size:14px}
.words dt{font-family:var(--mono);color:var(--ink)}
.words dd{margin:0;color:var(--mute)}
.why{margin:14px 0 0;font-size:13.5px;color:var(--faint)}
.state{display:inline-flex;align-items:center;gap:7px;font-size:12.5px;white-space:nowrap;
color:var(--mute);padding:3px 10px;border:1px solid var(--line2);border-radius:999px}
.state i{width:8px;height:8px;border-radius:50%;background:var(--faint);display:inline-block}
.s-edit i{background:var(--ok)}.s-lock i{background:var(--amber)}
.s-ref i{background:var(--blue)}
.tablewrap{overflow-x:auto;margin:18px 0;border:1px solid var(--line);border-radius:12px;
background:var(--panel)}
table{border-collapse:collapse;width:100%;font-size:14px}
caption{text-align:left;padding:12px 16px 0;font-size:12px;letter-spacing:.1em;
text-transform:uppercase;color:var(--faint);font-weight:600}
th,td{text-align:left;padding:9px 16px;border-bottom:1px solid var(--line);
vertical-align:top}
th{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--faint);
font-weight:600}
tr:last-child td{border-bottom:none}
td.m{font-family:var(--mono);font-size:13.5px;white-space:nowrap}
.glance td.m{white-space:normal;word-break:break-word}
.glance a{text-decoration:none}.glance a:hover{text-decoration:underline}
.glance .ex{color:var(--mute)}
.examples{list-style:none;padding:0;margin:16px 0}
.examples li{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:baseline;margin:6px 0}
.examples span.mono{cursor:copy;word-break:break-all}
.examples small{color:var(--faint);font-size:13px}
.path{font:14px var(--mono);padding:12px 16px;border-left:3px solid var(--line2);
background:var(--panel);border-radius:0 10px 10px 0;margin:18px 0;word-break:break-all}
.path::before{content:"On disk";display:block;font:600 11px var(--sans);
letter-spacing:.12em;text-transform:uppercase;color:var(--faint);margin-bottom:4px}
.note{color:var(--mute);font-size:14px;border-left:3px solid var(--line2);padding-left:14px}
.tree{margin:18px 0;padding:14px 18px;border:1px solid var(--line);border-radius:12px;
background:var(--panel)}
.tree .cap{font-weight:700;margin-bottom:8px}
.tree>div:not(.cap){display:grid;grid-template-columns:minmax(0,22em) minmax(0,1fr);gap:18px;
padding:3px 0;align-items:baseline}
.tree .mono{overflow-wrap:anywhere}
.tree small{color:var(--mute);font-size:13.5px}
.tree .d1 .mono{padding-left:1.4em}.tree .d2 .mono{padding-left:2.8em}
.tree .d3 .mono{padding-left:4.2em}.tree .d4 .mono{padding-left:5.6em}
nav .part{margin:16px 0 4px 10px;font-size:11px;font-weight:700;letter-spacing:.12em;
text-transform:uppercase;color:var(--faint)}
.change{background:var(--panel);border:1px solid var(--line2);border-top:3px solid var(--accent);
border-radius:12px;padding:24px 26px;margin-top:18px}
.change .lead{font-size:16px;color:var(--ink);margin:0 0 18px}
.points{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}
.points div{border-top:1px solid var(--line);padding-top:12px}
.points b{display:block;margin-bottom:4px}
.points span{color:var(--mute);font-size:14px}
.where{margin-top:20px;font:14px var(--mono);color:var(--mute)}
.where b{color:var(--ink);font-weight:600}
footer{margin-top:72px;padding-top:18px;border-top:1px solid var(--line);font-size:13px;
color:var(--faint)}
#toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:var(--ink);
color:var(--bg);padding:7px 14px;border-radius:8px;font-size:13px;opacity:0;
transition:opacity .15s;pointer-events:none}
#toast.on{opacity:1}
@media (max-width:860px){.wrap{display:block}nav{position:static;height:auto;
border-right:none;border-bottom:1px solid var(--line)}main{padding:32px 20px 64px}
h1{font-size:30px}.pattern{font-size:17px}}
@media print{:root{--bg:#fff;--panel:#fff;--panel2:#f1f1ef;--ink:#111;--mute:#444;
--faint:#666;--line:rgba(0,0,0,.15);--line2:rgba(0,0,0,.3);--tok:#111;--sep:#777}
nav,#toast{display:none}.wrap{display:block}main{padding:0;max-width:none}
section{break-inside:avoid-page;margin-top:36px}.rule,.tablewrap{break-inside:avoid}}
"""

JS = """
(function(){
var toast=document.getElementById('toast'),timer;
document.addEventListener('click',function(e){
  var el=e.target.closest('[data-copy]');
  if(!el||!navigator.clipboard)return;
  navigator.clipboard.writeText(el.getAttribute('data-copy')).then(function(){
    toast.textContent='Copied';toast.classList.add('on');
    clearTimeout(timer);timer=setTimeout(function(){toast.classList.remove('on')},1100);
  });
});
var links={};
document.querySelectorAll('nav a[href^="#"]').forEach(function(a){
  links[a.getAttribute('href').slice(1)]=a;});
if('IntersectionObserver' in window){
  var seen=new IntersectionObserver(function(entries){
    entries.forEach(function(en){
      if(!en.isIntersecting)return;
      Object.keys(links).forEach(function(k){links[k].classList.remove('on')});
      if(links[en.target.id])links[en.target.id].classList.add('on');
    });
  },{rootMargin:'-10% 0px -75% 0px'});
  document.querySelectorAll('main section[id]').forEach(function(s){seen.observe(s)});
}
})();
"""


def _inline(text: str) -> str:
    """Escape, then the three marks the document uses."""
    out = html.escape(str(text), quote=False)
    out = _CODE.sub(r"<code>\1</code>", out)
    out = _STRONG.sub(r"<strong>\1</strong>", out)
    return _EM.sub(r"<em>\1</em>", out)


def _pattern(text: str) -> str:
    """A pattern with its words and its separators told apart."""
    out = []
    for piece in _PIECE.findall(str(text)):
        kind = "t" if re.match(r"[A-Za-z0-9#$]", piece) else "s"
        out.append(f'<span class="{kind}">{html.escape(piece)}</span>')
    return "".join(out)


def _state(state: str) -> str:
    return (f'<span class="state {STATE_CLASS.get(state, "s-fix")}"><i></i>'
            f'{html.escape(convention_doc.STATE_TEXT.get(state, state))}</span>')


def _attr(text: str) -> str:
    return html.escape(str(text), quote=True)


def _block(kind: str, value) -> str:
    if kind == "p":
        return f"<p>{_inline(value)}</p>"
    if kind == "note":
        return f'<p class="note">{_inline(value)}</p>'
    if kind == "path":
        return f'<div class="path">{html.escape(value)}</div>'
    if kind == "tree":
        rows = "".join(
            f'<div class="d{min(int(depth), 4)}"><span class="mono">{html.escape(name)}</span>'
            f"<small>{_inline(what)}</small></div>" for depth, name, what in value["rows"])
        caption = f'<div class="cap">{html.escape(value["caption"])}</div>' \
            if value.get("caption") else ""
        return f'<div class="tree">{caption}{rows}</div>'
    if kind == "list":
        return "<ul>" + "".join(f"<li>{_inline(item)}</li>" for item in value) + "</ul>"
    if kind == "examples":
        rows = []
        for name, what in value:
            caption = f"<small>{html.escape(what)}</small>" if what else ""
            rows.append(f'<li><span class="mono" data-copy="{_attr(name)}">'
                        f"{html.escape(name)}</span>{caption}</li>")
        return '<ul class="examples">' + "".join(rows) + "</ul>"
    if kind == "table":
        mono = set(value.get("mono") or ())
        head = "".join(f"<th>{html.escape(h)}</th>" for h in value["head"])
        body = []
        for row in value["rows"]:
            cells = []
            for index, cell in enumerate(row):
                if index in mono:
                    cells.append(f'<td class="m">{html.escape(str(cell))}</td>')
                else:
                    cells.append(f"<td>{_inline(cell)}</td>")
            body.append("<tr>" + "".join(cells) + "</tr>")
        caption = f"<caption>{html.escape(value['caption'])}</caption>" \
            if value.get("caption") else ""
        return (f'<div class="tablewrap"><table>{caption}<thead><tr>{head}</tr></thead>'
                f"<tbody>{''.join(body)}</tbody></table></div>")
    if kind == "rule":
        words = ""
        if value.get("words"):
            words = '<dl class="words">' + "".join(
                f"<dt>{html.escape(word)}</dt><dd>{html.escape(meaning)}</dd>"
                for word, meaning in value["words"]) + "</dl>"
        why = f'<p class="why">{html.escape(value["why"])}</p>' if value.get("why") else ""
        if value["state"] == "editable":
            why = (f'<p class="why">Changed in {html.escape(convention_doc.WHERE_TO_EDIT)}'
                   " — read <a href=\"#changing\">Changing the convention</a> first.</p>")
        return (f'<div class="rule"><header><h3>{html.escape(value["title"])}</h3>'
                f'{_state(value["state"])}</header>'
                f'<div class="pattern" data-copy="{_attr(value["pattern"])}" '
                f'title="Click to copy">{_pattern(value["pattern"])}</div>'
                f'<div class="eg" data-copy="{_attr(value["example"])}" title="Click to copy">'
                f'{html.escape(value["example"])}</div>{words}{why}</div>')
    return ""


def render(doc: dict, version: str = "", today: str = "") -> str:
    """The whole page, as text."""
    today = today or date.today().isoformat()
    project = doc.get("project") or ""
    name = project or "THE PROTOCOL"
    protocol = doc.get("protocol", True)
    eyebrow, lead = doc["eyebrow"], doc["lead"]
    title = doc.get("title") or convention_doc.TITLE

    chips = []
    if project:
        chips.append(f'<span class="chip">{html.escape(project)}</span>')
        chips.append(f'<span class="chip">{html.escape(doc.get("abbreviation", ""))}</span>')
    if not protocol and not doc.get("prism"):
        changed = ", ".join(doc.get("changed_titles") or [])
        chips.append(f'<span class="chip hot">changed: {html.escape(changed)}</span>')
    elif not doc.get("prism"):
        chips.append('<span class="chip">unchanged</span>')

    nav = ['<a href="#glance">At a glance</a>']
    sections = []
    glance_rows = "".join(
        f'<tr><td><a href="#{_attr(row["anchor"])}">{html.escape(row["thing"])}</a></td>'
        f'<td class="m" data-copy="{_attr(row["pattern"])}">{html.escape(row["pattern"])}</td>'
        f'<td class="m ex" data-copy="{_attr(row["example"])}">{html.escape(row["example"])}</td>'
        "</tr>" for row in doc["glance"])
    sections.append(
        '<section id="glance"><h2>At a glance</h2><div class="tablewrap">'
        '<table class="glance"><thead><tr><th>Thing</th><th>Pattern</th><th>Example</th>'
        f"</tr></thead><tbody>{glance_rows}</tbody></table></div></section>")
    part = None
    for number, chapter in enumerate(doc["chapters"], 1):
        if chapter.get("part") and chapter.get("part") != part:
            part = chapter["part"]             # the list of chapters, grouped by part
            nav.append(f'<div class="part">{html.escape(part)}</div>')
        nav.append(f'<a href="#{_attr(chapter["id"])}">{html.escape(chapter["title"])}</a>')
        body = "".join(_block(kind, value) for kind, value in chapter["blocks"])
        sections.append(
            f'<section id="{_attr(chapter["id"])}"><h2><span class="n">{number:02d}</span>'
            f'{html.escape(chapter["title"])}</h2>{body}</section>')

    editing = doc.get("editing") or {}
    nav.append(f'<a href="#changing">{html.escape(editing.get("title", "Changing it"))}</a>')
    points = "".join(f"<div><b>{html.escape(title)}</b><span>{html.escape(text)}</span></div>"
                     for title, text in editing.get("points") or [])
    where = (f'<div class="where">Where: <b>{html.escape(editing["where"])}</b></div>'
             if editing.get("where") else "")
    sections.append(
        f'<section id="changing"><h2>{html.escape(editing.get("title", ""))}</h2>'
        f'<div class="change"><p class="lead">{html.escape(editing.get("lead", ""))}</p>'
        f'<div class="points">{points}</div>{where}</div></section>')

    legend = "".join(f"<div>{_state(state)}</div>"
                     for state in ("editable", "locked", "fixed", "reference"))
    made = f"ESCALE {html.escape(version)}" if version else "ESCALE"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — {html.escape(name)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<nav>
<div class="brand"><b>ESCALE</b> · THE PROTOCOL</div>
<div class="proj">{html.escape(title)}<small>{html.escape(name)}</small></div>
{''.join(nav)}
<div class="legend">{legend}</div>
</nav>
<main>
<div class="eyebrow">{html.escape(eyebrow)}</div>
<h1>{html.escape(title)}</h1>
<p class="lead">{html.escape(lead)}</p>
<div class="chips">{''.join(chips)}</div>
{''.join(sections)}
<footer>Made by {made} from the project's settings on {html.escape(today)}. This page is a
snapshot: after a change, open it again from ESCALE. Click a pattern or an example to copy it.
</footer>
</main>
</div>
<div id="toast"></div>
<script>{JS}</script>
</body>
</html>
"""


def write(project, target: Path | str | None = None) -> Path:
    """Write the page of *project* (THE PROTOCOL's own when ``None``) and
    return its file. Without *target* it goes in ESCALE's cache folder."""
    from escale import __version__
    from escale.core.osutil import user_cache_dir

    doc = convention_doc.build(project)
    if target is None:
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", doc.get("project") or "protocol") or "protocol"
        target = user_cache_dir() / "convention" / f"naming_convention_{slug}.html"
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(doc, __version__), encoding="utf-8")
    return target
