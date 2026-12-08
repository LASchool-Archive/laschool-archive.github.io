#!/usr/bin/env python3
"""Download the archived copy of a site from the Wayback Machine.

For every unique URL captured under HOST (within an optional date window) we
take the most recent successful (HTTP 200) capture and save its raw bytes
(the `id_` endpoint, i.e. without the Wayback toolbar or link rewriting).

Usage:
    fetch_wayback.py HOST OUTDIR [--from YYYYMMDD] [--to YYYYMMDD] [--root-host]

Writes OUTDIR/manifest.json mapping normalized URL -> capture info + local file.
"""
import argparse
import gzip
import hashlib
import zlib
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

CDX = "https://web.archive.org/cdx/search/cdx"
UA = "Mozilla/5.0 (LASchool archive recovery; personal preservation)"

# URLs that are never useful for a static archive.
SKIP = re.compile(
    r"(wp-json|/feed/?$|/feed/|xmlrpc\.php|wp-login|wp-admin|/admin|oembed|"
    r"replytocom=|/login|/register|/accounts/|/user/(login|register|password)|"
    r"track\.php|\?share=|/trackback/?$|/wp-cron|/cgi-bin/)",
    re.I,
)


# Shared politeness limiter: archive.org refuses connections when hit too hard.
_rate_lock = threading.Lock()
_next_ok = [0.0]
MIN_INTERVAL = float(os.environ.get("WAYBACK_INTERVAL", "1.0"))


def _throttle(penalty=0.0):
    with _rate_lock:
        now = time.time()
        if penalty:
            _next_ok[0] = max(_next_ok[0], now + penalty)
            return
        wait = _next_ok[0] - now
        _next_ok[0] = max(now, _next_ok[0]) + MIN_INTERVAL
    if wait > 0:
        time.sleep(wait)


def http_get(url, tries=8):
    delay = 3
    err = None
    for attempt in range(tries):
        _throttle()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.status, r.read(), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            if e.code in (404, 403, 410):
                return e.code, b"", ""
            err = e
            if e.code == 429:
                print(f"  {time.strftime('%H:%M')} rate limited (429), pausing 600s", file=sys.stderr)
                _throttle(penalty=600)
        except Exception as e:  # network hiccups, timeouts, refused connections
            err = e
            if "refused" in str(e).lower() or "reset" in str(e).lower():
                print(f"  {time.strftime('%H:%M')} connection refused, pausing 600s", file=sys.stderr)
                _throttle(penalty=600)
        time.sleep(delay)
        delay = min(delay * 2, 60)
    print(f"  FAILED {url}: {err}", file=sys.stderr)
    return None, b"", ""


STATIC_EXT = re.compile(
    r"\.(css|js|jpe?g|png|gif|bmp|svg|ico|webp|tiff?|woff2?|ttf|eot|otf|htc|swf|"
    r"pdf|docx?|pptx?|xlsx?|odt|zip|rar|mp3|mp4|m4a|mov|avi|flv|wmv|txt)$",
    re.I,
)

# Signatures of GoDaddy parking / later spam pages that replaced the real sites.
BAD_CONTENT = re.compile(
    rb"parked-content\.godaddy|P3PWPARK|sedoparking|This domain (may be|is) for sale|"
    rb"hugedomains|online-gambling|judi online|slot online|casino online",
    re.I,
)


def decode_body(body):
    """Wayback sometimes returns the stored (still gzip/deflate encoded) bytes."""
    if body[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(body)
        except Exception:
            try:
                return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(body)
            except Exception:
                return body
    return body


def sniff_mime(path, body, fallback):
    ext = STATIC_EXT.search(path)
    if ext:
        e = ext.group(1).lower()
        return {"css": "text/css", "js": "application/javascript", "pdf": "application/pdf",
                "svg": "image/svg+xml"}.get(e, "application/octet-stream" if e not in
                ("jpg", "jpeg", "png", "gif", "bmp", "ico", "webp") else "image/" + e)
    head = body[:2048].lstrip().lower()
    if head.startswith(b"<!doctype html") or b"<html" in head or b"<head" in head or b"<body" in head:
        return "text/html"
    if head.startswith(b"{") or head.startswith(b"["):
        return "application/json"
    if head.startswith(b"<?xml"):
        return "application/xml"
    return fallback


def normalize(url):
    """Canonical form used as a key: host lowercased, no www/port/scheme/fragment.

    Query strings are dropped for static assets (style.css?ver=4.5 -> style.css)."""
    p = urllib.parse.urlsplit(url.strip())
    host = (p.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    path = urllib.parse.unquote(p.path) or "/"
    path = re.sub(r"/{2,}", "/", path)
    q = "" if STATIC_EXT.search(path) else p.query
    return host + path + ("?" + q if q else "")


def local_path(norm, mimetype):
    """Map a normalized URL to a relative file path inside the site folder."""
    host, _, rest = norm.partition("/")
    path, _, query = rest.partition("?")
    is_html = "html" in mimetype
    if path == "" or path.endswith("/"):
        path += "index.html"
    if query:
        qs = re.sub(r"[^A-Za-z0-9._=-]+", "_", query)[:80]
        h = hashlib.md5(query.encode()).hexdigest()[:6]
        base, ext = os.path.splitext(path)
        if path.endswith("index.html"):
            base, ext = path[: -len(".html")], ".html"
        if is_html:
            ext = ".html"
        path = f"{base}__{qs}_{h}{ext}"
    elif is_html and not re.search(r"\.(html?|php|asp|aspx|jsp)$", path, re.I):
        # /faculty -> faculty/index.html so it works as a directory URL.
        path = path + "/index.html"
    elif is_html and re.search(r"\.(php|asp|aspx|jsp)$", path, re.I):
        path = path + ".html"
    # Sanitize characters that are awkward on disk / GitHub Pages.
    path = "/".join(re.sub(r'[<>:"\\|*\x00-\x1f]', "_", seg) for seg in path.split("/"))
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host")
    ap.add_argument("outdir")
    ap.add_argument("--from", dest="frm")
    ap.add_argument("--to")
    ap.add_argument("--root-host", action="store_true",
                    help="host is the bare domain: only match it and www., not subdomains")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    params = {
        "url": args.host + "/*",
        "fl": "timestamp,original,mimetype,statuscode,digest,length",
        "filter": "statuscode:200",
        "output": "json",
    }
    if args.frm:
        params["from"] = args.frm
    if args.to:
        params["to"] = args.to
    rows = []
    for prefix in ([args.host, "www." + args.host] if args.root_host else [args.host]):
        params["url"] = prefix + "/*"
        st, body, _ = http_get(CDX + "?" + urllib.parse.urlencode(params))
        if st != 200:
            sys.exit(f"CDX query failed for {prefix}: {st}")
        data = json.loads(body or b"[]")
        rows += data[1:] if data else []
    print(f"{args.host}: {len(rows)} captures")

    want_host = normalize("http://" + args.host).split("/")[0]
    cands = {}
    for ts, orig, mime, status, digest, length in rows:
        n = normalize(orig)
        if n.split("/")[0] != want_host or SKIP.search(n):
            continue
        cands.setdefault(n, {})[digest] = max(cands.get(n, {}).get(digest, ("",)), (ts, orig, mime))
    # Newest first; distinct content only.
    best = {n: sorted(d.values(), reverse=True) for n, d in cands.items()}
    print(f"{args.host}: {len(best)} unique URLs to fetch")

    os.makedirs(args.outdir, exist_ok=True)
    man_path = os.path.join(args.outdir, "manifest.json")
    manifest = json.load(open(man_path)) if os.path.exists(man_path) else {}

    # Earliest capture seen to be a parking/spam page; later captures are likely bad too.
    bad_after = [None]

    def fetch(n, captures):
        if n in manifest and manifest[n].get("ok"):
            return n, manifest[n]
        rec = {"ok": False, "tried": 0}
        b = bad_after[0]
        if b:
            captures = [c for c in captures if c[0] < b] + [c for c in captures if c[0] >= b]
        for ts, orig, mime in captures[:6]:
            url = f"https://web.archive.org/web/{ts}id_/{orig}"
            st, body, ctype = http_get(url)
            rec["tried"] += 1
            if st != 200 or not body:
                continue
            body = decode_body(body)
            if BAD_CONTENT.search(body[:20000]):
                bad_after[0] = min(bad_after[0] or ts, ts)
                continue
            mime = sniff_mime(n.partition("?")[0], body, (ctype or mime).split(";")[0].strip())
            rel = local_path(n, mime)
            dest = os.path.join(args.outdir, "files", rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(body)
            rec = {"ok": True, "timestamp": ts, "original": orig, "mimetype": mime,
                   "local": rel, "size": len(body)}
            break
        return n, rec

    done = 0
    with ThreadPoolExecutor(args.workers) as ex:
        futs = [ex.submit(fetch, n, i) for n, i in best.items()]
        for fut in as_completed(futs):
            n, rec = fut.result()
            manifest[n] = rec
            done += 1
            if done % 10 == 0:
                print(f"  {done}/{len(best)}")
                json.dump(manifest, open(man_path, "w"), indent=1)
    json.dump(manifest, open(man_path, "w"), indent=1)
    ok = sum(1 for r in manifest.values() if r.get("ok"))
    print(f"{args.host}: saved {ok}/{len(manifest)}")


if __name__ == "__main__":
    main()
