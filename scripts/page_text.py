#!/usr/bin/env python3
"""Print the visible text of HTML files (for quick inspection)."""
import html
import re
import sys

for path in sys.argv[1:]:
    t = open(path, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1\s*>", " ", t)
    t = re.sub(r"(?s)<!--.*?-->", " ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    print(f"=== {path}\n{re.sub(r'\s+', ' ', html.unescape(t)).strip()[:int(__import__('os').environ.get('N', 1500))]}\n")
