#!/usr/bin/env python3
"""Fill gaps in the 2012 edition with captures from the main domain.

Before the school (late 2011 to early 2012) the 2012 Calafate site lived at
www.laschool4education.com. Those captures have a fuller Scientific Program
(the academic committee) and the Students tab, which later captures of
2012.laschool4education.com lack.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_wayback import BAD_CONTENT, decode_body, http_get, local_path, normalize  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw", "2012")

# (timestamp, URL on the main domain, path on the 2012 site)
PAGES = [
    ("20120107105749", "http://www.laschool4education.com:80/?q=panel/scientific", "/?q=panel/scientific"),
    ("20120107105717", "http://www.laschool4education.com:80/?q=node/14", "/?q=node/14"),
]


def main():
    mp = os.path.join(RAW, "manifest.json")
    man = json.load(open(mp))
    for ts, src, path in PAGES:
        key = normalize("http://2012.laschool4education.com" + path)
        if man.get(key, {}).get("supplement"):
            continue
        st, body, _ = http_get(f"https://web.archive.org/web/{ts}id_/{src}")
        body = decode_body(body)
        if st != 200 or not body or BAD_CONTENT.search(body[:20000]):
            print(f"skip {src}: {st}")
            continue
        rel = local_path(key, "text/html")
        dest = os.path.join(RAW, "files", rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "wb").write(body)
        man[key] = {"ok": True, "timestamp": ts, "original": "http://2012.laschool4education.com" + path,
                    "mimetype": "text/html", "local": rel, "size": len(body),
                    "supplement": True, "source": src}
        print(f"added {key} from {src} ({ts})")
    json.dump(man, open(mp, "w"), indent=1)


if __name__ == "__main__":
    main()
