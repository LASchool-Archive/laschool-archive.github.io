#!/usr/bin/env python3
"""Add single files to an edition from the Wayback Machine (nearest capture to TIMESTAMP).

Usage:
    add_capture.py EDITION TIMESTAMP URL [URL ...]

Used for files the bulk download missed, e.g. logos referenced from another host.
"""
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_site import ext_local, is_laschool  # noqa: E402
from fetch_wayback import BAD_CONTENT, decode_body, http_get, local_path, normalize, sniff_mime  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    edition, ts, urls = sys.argv[1], sys.argv[2], sys.argv[3:]
    raw = os.path.join(ROOT, "raw", edition)
    mp = os.path.join(raw, "manifest.json")
    man = json.load(open(mp))
    for url in urls:
        key = normalize(url)
        if man.get(key, {}).get("ok"):
            print(f"have {key}")
            continue
        st, body, ctype = http_get(f"https://web.archive.org/web/{ts}id_/{url}", tries=3)
        body = decode_body(body)
        if st != 200 or not body or BAD_CONTENT.search(body[:20000]):
            print(f"missing {url} ({st})")
            continue
        host = key.split("/")[0]
        mime = sniff_mime(key.partition("?")[0], body, (ctype or "").split(";")[0])
        rel = local_path(key, mime) if is_laschool(host) else ext_local(url)
        dest = os.path.join(raw, "files", rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "wb").write(body)
        man[key] = {"ok": True, "timestamp": ts, "original": url, "mimetype": mime,
                    "local": rel, "size": len(body), "extra": True}
        print(f"added {key} -> {rel} ({len(body)} bytes)")
    json.dump(man, open(mp, "w"), indent=1)


if __name__ == "__main__":
    main()
