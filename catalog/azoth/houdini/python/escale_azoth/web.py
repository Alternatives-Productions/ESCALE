"""Reading a page of a documentation site.

AZOTH may fetch a page only from the sites the user listed (settings →
``web.sites``; by default SideFX's documentation, OpenUSD's, Python's and
Qt's). The page is turned into plain text — menus, scripts and styling
dropped — and cut to a size a model can read.

Rules that are not negotiable: ``https`` only; the site must be on the
list (a sub-site of a listed one counts); a redirect to a site that is not
on the list is refused. Nothing about the user or the scene is sent — only
the address asked for.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlparse

from .providers import _ssl_context

PAGE_MAX = 15000             # characters handed over at once
DOWNLOAD_MAX = 3_000_000     # bytes read from the site
AGENT = "escale-azoth/0.4 (documentation reader)"
_SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "form",
         "button", "iframe", "head"}
_BLOCK = {"p", "div", "section", "article", "li", "tr", "br", "table", "ul", "ol",
          "dl", "dt", "dd", "blockquote"}
_HEAD = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "##### ", "h6": "###### "}


class WebProblem(Exception):
    """The page cannot be read; the message says why."""


def allowed(host: str, sites) -> bool:
    host = (host or "").lower().rstrip(".")
    for site in sites or ():
        site = str(site).strip().lower().lstrip(".")
        site = site.split("//")[-1].split("/")[0]
        if site and (host == site or host.endswith("." + site)):
            return True
    return False


def check(url: str, sites) -> str:
    parsed = urlparse(str(url).strip())
    if parsed.scheme != "https":
        raise WebProblem("Only https:// addresses can be read.")
    if not allowed(parsed.hostname or "", sites):
        listed = ", ".join(str(s) for s in sites or ()) or "none"
        raise WebProblem(f"{parsed.hostname} is not one of the documentation sites the user "
                         f"allows ({listed}). The user can add it in AZOTH's settings.")
    return parsed.geturl()


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list = []
        self.skip = 0
        self.pre = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in _SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "pre":
            self.pre += 1
            self.parts.append("\n```\n")
        elif tag in _HEAD:
            self.parts.append("\n\n" + _HEAD[tag])
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in _BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.parts.append("\n```\n")
        elif tag in _HEAD or tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self.skip:
            return
        self.parts.append(data if self.pre else re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> tuple:
    """``(title, text)`` of an HTML page."""
    parser = _Text()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass
    text = "".join(parser.parts)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return parser.title.strip(), text.strip()


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, sites):
        self.sites = sites

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(newurl, self.sites)                # a redirect off the list stops here
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(url: str, sites, timeout: float = 30.0) -> tuple:
    opener = urllib.request.build_opener(
        _Redirects(sites), urllib.request.HTTPSHandler(context=_ssl_context()))
    request = urllib.request.Request(url, headers={"User-Agent": AGENT,
                                                   "Accept": "text/html,text/plain,*/*;q=0.5"})
    try:
        with opener.open(request, timeout=timeout) as answer:
            kind = (answer.headers.get("Content-Type") or "").lower()
            raw = answer.read(DOWNLOAD_MAX + 1)
            return kind, raw, answer.geturl()
    except urllib.error.HTTPError as exc:
        raise WebProblem(f"The site answered error {exc.code} for {url}.") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise WebProblem(f"Could not reach the site: {getattr(exc, 'reason', exc)}") from exc


def fetch(url: str, sites, offset: int = 0, download=None) -> str:
    """The text of one page of an allowed site."""
    url = check(url, sites)
    kind, raw, final = (download or _download)(url, sites)
    check(final, sites)
    if not any(mark in kind for mark in ("text/", "json", "xml", "markdown")) and kind:
        raise WebProblem(f"That address is not a page of text ({kind.split(';')[0]}).")
    cut = len(raw) > DOWNLOAD_MAX
    text = raw[:DOWNLOAD_MAX].decode("utf-8", "replace")
    title = ""
    if "html" in kind or text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        title, text = html_to_text(text)
    offset = max(0, int(offset or 0))
    part = text[offset:offset + PAGE_MAX]
    rest = len(text) - offset - len(part)
    out = [f"# {title}" if title else "", f"({final})", "", part]
    if rest > 0:
        out.append(f"\n[{rest} more characters: ask again with offset={offset + len(part)}]")
    if cut:
        out.append("\n[the page is very large: only its beginning was read]")
    return "\n".join(line for line in out if line is not None).strip()


def web_fetch(args: dict, ctx=None) -> str:
    """The tool."""
    web = (getattr(ctx, "settings", None) or {}).get("web") or {}
    if not web.get("fetch", True):
        raise WebProblem("Reading web pages is switched off in AZOTH's settings.")
    return fetch(str(args.get("url") or ""), web.get("sites") or [],
                 int(args.get("offset") or 0), download=args.get("_download"))
