#!/usr/bin/env python3
"""Write docs/_contact.html: the largest images of each edition, for picking cover photos."""
import json, os, re, urllib.parse
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = ['<html><body style="font:11px sans-serif;margin:8px">']
for key, folder in [("2011","2011"),("2012","2012"),("2013","2013"),("2014","2014"),("2015","2015"),("2016","2016"),("2018","2018")]:
    mp = os.path.join(ROOT, "raw", key, "manifest.json")
    if not os.path.exists(mp): continue
    imgs = [r for r in json.load(open(mp)).values() if r.get("ok") and re.search(r"\.(jpe?g|png)$", r["local"], re.I)
            and not re.search(r"(themes|plugins|-\d+x\d+\.)", r["local"])]
    imgs.sort(key=lambda r: -r["size"])
    out.append(f"<h3>{key}</h3><div style='display:flex;flex-wrap:wrap;gap:4px'>")
    for i, r in enumerate(imgs[:24]):
        src = urllib.parse.quote(f"{folder}/{r['local']}")
        out.append(f"<div style='width:150px'><img src='{src}' style='width:150px;height:100px;object-fit:cover'><br>{key}-{i} {os.path.basename(r['local'])[:28]}</div>")
    out.append("</div>")
open(os.path.join(ROOT, "docs", "_contact.html"), "w").write("".join(out))
