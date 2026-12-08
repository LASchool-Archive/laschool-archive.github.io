#!/usr/bin/env python3
"""Turn the raw Wayback downloads (raw/<edition>/) into a static site (docs/<dir>/).

Every link in HTML/CSS is resolved against the page's original URL and, if
we recovered the target, rewritten to a relative path inside docs/.  Missing
targets on laschool hosts point to the Wayback Machine instead.

Usage:
    build_site.py [--fetch-missing]   # optionally try to recover referenced-but-missing files
"""
import argparse
import html
import json
import os
import re
import shutil
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_wayback import BAD_CONTENT, STATIC_EXT, decode_body, http_get, local_path, normalize, sniff_mime  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
SITE = os.path.join(ROOT, "docs")
DOMAIN = "laschool4education.com"

# raw folder -> (host, output folder)
EDITIONS = {
    "root-2010": (DOMAIN, "2010"),
    "root-2011": (DOMAIN, "2012-announcement"),
    "root-hub": (DOMAIN, "hub"),
    "2011": ("2011." + DOMAIN, "2011"),
    "2012": ("2012." + DOMAIN, "2012"),
    "2013": ("2013." + DOMAIN, "2013"),
    "2014": ("2014." + DOMAIN, "2014"),
    "2015": ("2015." + DOMAIN, "2015"),
    "2016": ("2016." + DOMAIN, "2016"),
    "2018": ("2018." + DOMAIN, "2018"),
}
ROOT_ERAS = ["root-hub", "root-2011", "root-2010"]

SKIP_SCHEMES = ("#", "mailto:", "javascript:", "data:", "tel:", "about:", "{", "%7b")
NO_FETCH_HOSTS = re.compile(
    r"(google-analytics|googletagmanager|doubleclick|facebook|twitter|fonts\.googleapis|"
    r"fonts\.gstatic|s\.w\.org|gravatar|addthis|sharethis|statcounter|wordpress\.com/stats)",
    re.I,
)
EXTERNAL_FETCH_EXT = re.compile(r"\.(jpe?g|png|gif|bmp|webp|pdf|docx?|pptx?|css|js|woff2?|ttf|eot|svg)$", re.I)

ATTR_RE = re.compile(
    r"""(\b(?:href|src|data-src|data-lazy-src|data-original|data-bg|data-full|data-large_image|"""
    r"""poster|background|action|data-thumb)\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""",
    re.I,
)
SRCSET_RE = re.compile(r"""(\b(?:srcset|data-srcset)\s*=\s*)(["'])(.*?)\2""", re.I | re.S)
CSSURL_RE = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)'"\s]*))\s*\)""", re.I)
IMPORT_RE = re.compile(r"""(@import\s+)(["'])(.*?)\2""", re.I)
CODE_EXT = re.compile(r"\.(js|css)$", re.I)
BLANK_GIF = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"

# Small CSS fixes for archived pages whose missing scripts left content hidden.
ARCHIVE_FIXES = {
    # The 2010 site's stylesheet and logo were only captured later as spam pages.
    "root-2010": """<style id="archive-fix">
body { max-width: 52rem; margin: 2rem auto; padding: 0 1.5rem; font: 16px/1.6 Arial, Helvetica, sans-serif; color: #222; }
img[src^="data:"], img[src*="web.archive.org"] { display: none; }
a { color: #1f6fa8; }
</style>""",
    # The 2018 theme (Avada) shows a spinner until its slider script runs; that script was
    # never archived, so show the first slide as a static banner instead.
    "2018": """<style id="archive-fix">
.fusion-slider-loading { display: none !important; }
.tfs-slider, .tfs-slider .slides, .tfs-slider .slides > li:first-child,
.tfs-slider .slides > li:first-child * { visibility: visible !important; opacity: 1 !important; }
.tfs-slider .slides { list-style: none; margin: 0; padding: 0; }
.tfs-slider .slides > li { display: none; position: relative; }
.tfs-slider .slides > li:first-child { display: block !important; }
.tfs-slider .background { background-size: cover; background-position: center; }
.tfs-slider .slide-content-container {
  position: absolute; inset: 0; padding: 0 8%; transform: none !important;
  display: flex !important; align-items: center; justify-content: center; text-align: center;
}
</style>""",
}

SHARED_DRUPAL = [
    ("/sites/default/files/", "/sites/2012.laschool4education.com/files/"),
    ("/sites/all/", "/sites/all/"),
    ("/misc/", "/misc/"),
    ("/modules/", "/modules/"),
]

TAG_RE = re.compile(r"<[A-Za-z][^>]*>", re.S)
SCRIPT_RE = re.compile(r"(<script\b[^>]*>)(.*?)(</script\s*>)", re.I | re.S)
BASE_RE = re.compile(r"""<base\s[^>]*href\s*=\s*["']?([^"'\s>]+)[^>]*>""", re.I)


def load():
    eds = {}
    for key, (host, out) in EDITIONS.items():
        mp = os.path.join(RAW, key, "manifest.json")
        if not os.path.exists(mp):
            print(f"skip {key}: not downloaded", file=sys.stderr)
            continue
        full = json.load(open(mp))
        man = {n: r for n, r in full.items() if r.get("ok")}
        eds[key] = {"host": host, "out": out, "man": man,
                    "lower": {n.lower(): n for n in man},
                    # Tried, but the archive holds no usable copy (e.g. only parking pages).
                    "failed": {n for n, r in full.items() if not r.get("ok")}}
    return eds


def aliases(n):
    host, _, rest = n.partition("/")
    path, _, q = rest.partition("?")
    path = "/" + path
    out = [n]
    m = re.fullmatch(r"(p|page_id)=(\d+)", q)
    if m:
        other = "page_id" if m.group(1) == "p" else "p"
        out += [f"{host}{path}?{other}={m.group(2)}", f"{host}{path.rstrip('/')}/index.php?{other}={m.group(2)}"]
    if q:
        out.append(f"{host}{path.rstrip('/')}/index.php?{q}")
        if path.endswith("index.php"):
            out.append(f"{host}{path[:-9]}?{q}")
    if path.endswith("/"):
        for idx in ("index.php", "index.html", "index.htm"):
            out.append(f"{host}{path}{idx}" + (f"?{q}" if q else ""))
        out.append(f"{host}{path.rstrip('/') or '/'}" + (f"?{q}" if q else ""))
    else:
        out.append(f"{host}{path}/" + (f"?{q}" if q else ""))
    for idx in ("/index.php", "/index.html", "/index.htm"):
        if path.endswith(idx):
            out.append(f"{host}{path[: -len(idx)]}/" + (f"?{q}" if q else ""))
    return out


class Resolver:
    def __init__(self, eds):
        self.eds = eds
        self.by_host = {}
        for key, e in eds.items():
            if e["host"] != DOMAIN:
                self.by_host[e["host"]] = key

    def candidates(self, host, ctx):
        if host == DOMAIN:
            order = ([ctx] if ctx in ROOT_ERAS else []) + ROOT_ERAS
            return [k for k in dict.fromkeys(order) if k in self.eds]
        k = self.by_host.get(host)
        return [k] if k else []

    def find(self, n, ctx):
        host = n.split("/")[0]
        hit = self._find(n, ctx)
        if hit or host != DOMAIN:
            return hit
        # The main domain and 2012.laschool4education.com were one Drupal install; the main
        # domain's theme files were never archived, but the 2012 copies are identical.
        path = n[len(host):]
        for prefix, repl in SHARED_DRUPAL:
            if path.startswith(prefix):
                return self._find("2012." + DOMAIN + repl + path[len(prefix):], ctx)
        return None

    def _find(self, n, ctx):
        host = n.split("/")[0]
        for key in self.candidates(host, ctx):
            e = self.eds[key]
            for a in aliases(n):
                if a in e["man"]:
                    return key, a
                if a.lower() in e["lower"]:
                    return key, e["lower"][a.lower()]
        return None


def owner_for_host(eds, host, ctx):
    if host == DOMAIN:
        return ctx if ctx in ROOT_ERAS else "root-hub"
    for k, e in eds.items():
        if e["host"] == host:
            return k
    return None


def is_laschool(host):
    return host == DOMAIN or host.endswith("." + DOMAIN)


def ext_local(absurl):
    p = urllib.parse.urlsplit(absurl)
    path = urllib.parse.unquote(p.path) or "/"
    return "_external/" + (p.hostname or "unknown").lower() + "/" + local_path("x" + path, "")


def process_file(eds, res, key, n, rec, misses, write):
    e = eds[key]
    src = os.path.join(RAW, key, "files", rec["local"])
    dst = os.path.join(SITE, e["out"], rec["local"])
    mime = rec["mimetype"]
    is_html = "html" in mime
    is_css = "css" in mime or rec["local"].endswith(".css")
    if write:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not (is_html or is_css):
        if write:
            shutil.copyfile(src, dst)
        return
    raw = open(src, "rb").read()
    try:
        text, enc = raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        text, enc = raw.decode("cp1252", errors="replace"), "cp1252"

    base = rec["original"]
    if is_html:
        m = BASE_RE.search(text)
        if m:
            base = urllib.parse.urljoin(base, html.unescape(m.group(1)))
            text = BASE_RE.sub("", text)
    here_dir = os.path.dirname(os.path.join(e["out"], rec["local"]))

    def rewrite(url, kind="link"):
        u = html.unescape(url.strip()) if is_html else url.strip()
        # WordPress sometimes encodes the query separator: style.css%3Fver=4.5
        u = re.sub(r"(\.(?:js|css|png|jpe?g|gif|svg|woff2?|ttf|eot))%3F", r"\1?", u, flags=re.I)
        if not u or u.lower().startswith(SKIP_SCHEMES) or "web.archive.org" in u:
            return None
        if u.startswith("//"):
            u = "http:" + u
        try:
            absu = urllib.parse.urljoin(base, u)
        except ValueError:
            return None
        sp = urllib.parse.urlsplit(absu)
        if sp.scheme not in ("http", "https"):
            return None
        frag = ("#" + sp.fragment) if sp.fragment else ""
        absu = absu.split("#")[0]
        nn = normalize(absu)
        host = nn.split("/")[0]
        hit = res.find(nn, key)
        if hit:
            k2, n2 = hit
            target = os.path.join(eds[k2]["out"], eds[k2]["man"][n2]["local"])
            rel = os.path.relpath(target, here_dir)
            return urllib.parse.quote(rel, safe="/=_.-~") + frag
        if is_laschool(host):
            misses.add((key, absu, rec["timestamp"], kind))
            # The year subdomains were downloaded completely, so a file missing there was never
            # archived (or only as a parking page). Linking to the Wayback Machine for it just
            # makes the page hang. The main domain's download may still be in progress.
            owner = res.candidates(host, key)
            dead = host != DOMAIN or any(nn in eds[k]["failed"] for k in owner)
            if CODE_EXT.search(sp.path):
                return "data:,"
            if dead and kind == "asset":
                return BLANK_GIF
            return f"https://web.archive.org/web/{rec['timestamp']}/{absu}" + frag
        if kind == "asset" or EXTERNAL_FETCH_EXT.search(sp.path):
            if not NO_FETCH_HOSTS.search(host) and EXTERNAL_FETCH_EXT.search(sp.path):
                misses.add((key, absu, rec["timestamp"], "external"))
        return None

    def attr_sub(m):
        val = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
        kind = "link" if m.group(1).strip().lower().startswith(("href", "action")) else "asset"
        new = rewrite(val, kind)
        if new is None:
            return m.group(0)
        return f'{m.group(1)}"{html.escape(new, quote=True) if is_html else new}"'

    def srcset_sub(m):
        parts = []
        for item in m.group(3).split(","):
            bits = item.strip().split()
            if bits:
                new = rewrite(bits[0], "asset")
                if new:
                    bits[0] = html.escape(new, quote=True)
            parts.append(" ".join(bits))
        return f"{m.group(1)}{m.group(2)}{', '.join(parts)}{m.group(2)}"

    def cssurl_sub(m):
        val = next(g for g in m.groups() if g is not None)
        new = rewrite(val, "asset")
        # Unquoted: the path is percent-encoded, and quotes would break style="..." attributes.
        return f"url({new})" if new else m.group(0)

    def import_sub(m):
        new = rewrite(m.group(3), "asset")
        return f"{m.group(1)}{m.group(2)}{new}{m.group(2)}" if new else m.group(0)

    def tag_sub(m):
        t = SRCSET_RE.sub(srcset_sub, m.group(0))
        t = ATTR_RE.sub(attr_sub, t)
        return CSSURL_RE.sub(cssurl_sub, t)

    if is_html:
        # Only touch attributes of real tags; leave inline JavaScript bodies alone.
        out, pos = [], 0
        for m in SCRIPT_RE.finditer(text):
            chunk = text[pos:m.start()]
            chunk = TAG_RE.sub(tag_sub, chunk)
            chunk = IMPORT_RE.sub(import_sub, CSSURL_RE.sub(cssurl_sub, chunk))
            out += [chunk, TAG_RE.sub(tag_sub, m.group(1)), m.group(2), m.group(3)]
            pos = m.end()
        chunk = TAG_RE.sub(tag_sub, text[pos:])
        out.append(IMPORT_RE.sub(import_sub, CSSURL_RE.sub(cssurl_sub, chunk)))
        text = "".join(out)
    else:
        text = IMPORT_RE.sub(import_sub, CSSURL_RE.sub(cssurl_sub, text))
    if is_html and key in ARCHIVE_FIXES:
        text = re.sub(r"</head>", lambda m: ARCHIVE_FIXES[key] + "\n</head>", text, count=1, flags=re.I)
    if write:
        with open(dst, "w", encoding=enc, errors="replace") as f:
            f.write(text)


def fetch_missing(eds, misses):
    """Try Wayback's nearest-capture lookup for referenced-but-missing URLs."""
    todo = {}
    for key, absu, ts, kind in misses:
        host = normalize(absu).split("/")[0]
        if kind == "link" and not is_laschool(host):
            continue
        owner = owner_for_host(eds, host, key) if is_laschool(host) else key
        if owner is None:
            continue
        todo.setdefault((owner, normalize(absu)), (absu, ts, is_laschool(host)))
    print(f"fetch-missing: trying {len(todo)} URLs")

    def go(item):
        (owner, nn), (absu, ts, local) = item
        st, body, ctype = http_get(f"https://web.archive.org/web/{ts}id_/{absu}", tries=3)
        if st != 200 or not body:
            return None
        body = decode_body(body)
        if BAD_CONTENT.search(body[:20000]):
            return None
        mime = sniff_mime(nn.partition("?")[0], body, (ctype or "").split(";")[0])
        rel = local_path(nn, mime) if local else ext_local(absu)
        dest = os.path.join(RAW, owner, "files", rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "wb").write(body)
        return owner, nn, {"ok": True, "timestamp": ts, "original": absu, "mimetype": mime,
                           "local": rel, "size": len(body), "extra": True}

    got = 0
    with ThreadPoolExecutor(1) as ex:  # archive.org rate limits hard
        for r in ex.map(go, todo.items()):
            if r:
                owner, nn, rec = r
                eds[owner]["man"][nn] = rec
                eds[owner]["lower"][nn.lower()] = nn
                got += 1
    for key, e in eds.items():
        mp = os.path.join(RAW, key, "manifest.json")
        full = json.load(open(mp))
        full.update({n: r for n, r in e["man"].items() if r.get("extra")})
        json.dump(full, open(mp, "w"), indent=1)
    print(f"fetch-missing: recovered {got}")
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch-missing", action="store_true")
    ap.add_argument("--rounds", type=int, default=2)
    args = ap.parse_args()
    eds = load()

    # External files are looked up by their original absolute URL.
    def install_external_lookup():
        for key, e in eds.items():
            for n, r in list(e["man"].items()):
                if r.get("extra") and not is_laschool(n.split("/")[0]):
                    e.setdefault("ext", {})[n] = r

    class Res(Resolver):
        def find(self, n, ctx):
            hit = super().find(n, ctx)
            if hit:
                return hit
            if ctx in eds and n in eds[ctx].get("ext", {}):
                return ctx, n
            return None

    rounds = args.rounds if args.fetch_missing else 0
    for _ in range(rounds):
        install_external_lookup()
        res = Res(eds)
        misses = set()
        for key, e in eds.items():
            for n, rec in e["man"].items():
                process_file(eds, res, key, n, rec, misses, write=False)
        if not fetch_missing(eds, misses):
            break

    install_external_lookup()
    res = Res(eds)
    for key, e in eds.items():
        out = os.path.join(SITE, e["out"])
        if os.path.exists(out):
            shutil.rmtree(out)
    misses = set()
    for key, e in eds.items():
        for n, rec in e["man"].items():
            process_file(eds, res, key, n, rec, misses, write=True)
        print(f"built {e['out']}: {len(e['man'])} files")
    with open(os.path.join(ROOT, "logs", "unresolved.tsv"), "w") as f:
        for m in sorted(misses):
            f.write("\t".join(m) + "\n")
    print(f"unresolved references: {len(misses)} (logs/unresolved.tsv)")


if __name__ == "__main__":
    main()
