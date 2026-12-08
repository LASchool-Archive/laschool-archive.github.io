#!/usr/bin/env python3
"""Build the landing page (docs/index.html) and per-edition photo galleries (docs/photos/)."""
import html
import json
import os
import re
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
SITE = os.path.join(ROOT, "docs")

# year, raw folder, site folder, place, country, dates, lat, lon
EDITIONS = [
    ("2011", "2011", "2011", "San Pedro de Atacama", "Chile", "7–18 March 2011", -22.91, -68.20),
    ("2012", "2012", "2012", "El Calafate, Patagonia", "Argentina", "5–16 March 2012", -50.34, -72.26),
    ("2013", "2013", "2013", "Itacaré, Bahia", "Brazil", "4–15 March 2013", -14.28, -38.99),
    ("2014", "2014", "2014", "Punta del Este", "Uruguay", "10–22 March 2014", -34.96, -54.95),
    ("2015", "2015", "2015", "San Pedro de Atacama", "Chile", "9–19 March 2015", -22.91, -68.20),
    ("2016", "2016", "2016", "Estancia near Buenos Aires", "Argentina", "7–18 March 2016", -34.60, -58.90),
    ("2018", "2018", "2018", "Termas El Corazón", "Chile", "17–22 June 2018", -32.83, -70.62),
]
# Early pages from the main domain that are worth keeping.
EARLY = [
    ("2010", "root-2010", "2010", "The first website, announcing a school in San Pedro de Atacama for "
     "15–26 March 2010. The school took place a year later, in March 2011."),
    ("2011", "root-2011", "2012-announcement", "The main site in 2011, announcing the second school in "
     "El Calafate, with a tab for the 2011 Atacama school."),
    ("2013–19", "root-hub", "hub", "The main laschool4education.com page from the later years, "
     "which pointed to each year's site."),
]

IMG = re.compile(r"\.(jpe?g|png|gif|webp)$", re.I)
SKIP_IMG = re.compile(
    r"(/themes/|/plugins/|wp-includes|/misc/|/modules/|/libjs|/imag/|/images/(bg|icon|btn|bullet)|"
    r"favicon|sprite|spacer|loader|loading|arrow|icon|button|logo|emoji|/_external/[^/]*(facebook|twitter))",
    re.I,
)
WP_SIZE = re.compile(r"-\d{2,4}x\d{2,4}(?=\.\w+$)")


def photos_for(raw_key, out):
    mp = os.path.join(RAW, raw_key, "manifest.json")
    if not os.path.exists(mp):
        return []
    man = json.load(open(mp))
    locs = {r["local"]: r for r in man.values() if r.get("ok")}
    picks = {}
    for loc, r in locs.items():
        if not IMG.search(loc) or SKIP_IMG.search(loc) or r.get("size", 0) < 12000:
            continue
        # Prefer the full-size WordPress upload over its resized variants.
        key = WP_SIZE.sub("", loc).lower()
        if key not in picks or (not WP_SIZE.search(loc)) or r["size"] > picks[key]["size"]:
            if key in picks and not WP_SIZE.search(picks[key]["local"]) and WP_SIZE.search(loc):
                continue
            picks[key] = r
    return sorted(picks.values(), key=lambda r: r["local"])


def href(*parts):
    return urllib.parse.quote("/".join(parts), safe="/=_.-~")


LABEL_LEFT = {"2016"}  # keeps the 2014 and 2016 labels apart


def constellation(points):
    """SVG of the school locations, projected from lat/lon and joined in year order."""
    lon0, lon1, lat0, lat1 = -78.0, -34.0, -54.0, -10.0
    W, H = 440.0, 440.0 * (lat1 - lat0) / (lon1 - lon0) * 1.12

    def xy(lat, lon):
        return (lon - lon0) / (lon1 - lon0) * W, (lat1 - lat) / (lat1 - lat0) * H

    pts = [(y, *xy(la, lo)) for y, la, lo in points]
    d = f"M{pts[0][1]:.1f},{pts[0][2]:.1f}"
    for (_, x0, y0), (_, x1, y1) in zip(pts, pts[1:]):
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        # Bow each segment sideways, like a dendrite rather than a ruler line.
        nx, ny = -(y1 - y0), (x1 - x0)
        n = max((nx * nx + ny * ny) ** 0.5, 1)
        bow = 0.18 * ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        d += f" Q{mx + nx / n * bow:.1f},{my + ny / n * bow:.1f} {x1:.1f},{y1:.1f}"
    nodes = []
    seen = {}
    for i, (year, x, y) in enumerate(pts):
        k = (round(x / 14), round(y / 14))
        off = seen.get(k, 0)
        seen[k] = off + 1
        left = x >= W * 0.62 or year in LABEL_LEFT
        lx, anchor = (x - 12, "end") if left else (x + 12, "start")
        nodes.append(
            f'<a href="#y{year}" class="node" style="--i:{i}">'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="9" class="halo"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" class="dot"/>'
            f'<text x="{lx:.1f}" y="{y + 4 + off * 15:.1f}" text-anchor="{anchor}">{year}</text></a>'
        )
    grid = "".join(
        f'<line x1="0" x2="{W:.0f}" y1="{xy(-lat, lon0)[1]:.1f}" y2="{xy(-lat, lon0)[1]:.1f}"/>'
        f'<text x="{W:.0f}" y="{xy(-lat, lon0)[1] - 4:.1f}" text-anchor="end">{lat}°S</text>'
        for lat in (20, 30, 40, 50)
    )
    return (
        f'<svg class="constellation" viewBox="-20 -10 {W + 40:.0f} {H + 20:.0f}" role="img" '
        f'aria-label="Map of the LASchool locations from 2011 to 2018, joined in order">'
        f'<g class="graticule" aria-hidden="true">{grid}</g>'
        f'<path class="route" d="{d}" pathLength="1"/>{"".join(nodes)}</svg>'
    )


def fmt_coord(lat, lon):
    return f"{abs(lat):.2f}°{'S' if lat < 0 else 'N'} {abs(lon):.2f}°{'W' if lon < 0 else 'E'}"


HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="Recovered websites of the Latin American School for Education, Cognitive and Neural Sciences, 2011–2018.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..900&family=IBM+Plex+Mono:wght@400;500&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{css}">
</head>
<body>
"""


def build_index(stats):
    pts = [(y, la, lo) for y, _, _, _, _, _, la, lo in EDITIONS]
    rows = []
    for (year, raw_key, out, place, country, dates, lat, lon) in EDITIONS:
        n_pages, n_photos = stats[raw_key]
        photo_link = (f'<a class="photos" href="photos/{year}.html">{n_photos} photos</a>'
                      if n_photos else '<span class="photos none">No photos survived</span>')
        if os.path.exists(os.path.join(SITE, out, "index.html")):
            links = (f'\n      <a class="open" href="{href(out, "index.html")}">Open the {year} site</a>'
                     f'\n      {photo_link}\n      <span class="count">{n_pages} pages recovered</span>')
        else:
            links = '\n      <span class="count">Still being recovered</span>'
        rows.append(f"""
  <li class="edition" id="y{year}">
    <a class="year" href="{href(out, 'index.html') if links.count('href') else '#y' + year}">{year}</a>
    <div class="where">
      <p class="place">{html.escape(place)}<span class="country">{html.escape(country)}</span></p>
      <p class="meta"><span>{html.escape(dates)}</span><span>{fmt_coord(lat, lon)}</span></p>
    </div>
    <div class="links">{links}
    </div>
  </li>""")
    early = "".join(
        f'<li><a href="{href(out, "index.html")}"><span class="when">{when}</span>'
        f'<span class="what">{html.escape(desc)}</span></a></li>'
        for when, raw_key, out, desc in EARLY if os.path.exists(os.path.join(SITE, out, "index.html"))
    )
    body = f"""<header class="hero">
  <div class="intro">
    <p class="eyebrow">Latin American School for Education, Cognitive and Neural Sciences</p>
    <h1>LA<span>School</span></h1>
    <p class="lede">Seven times between 2011 and 2018, students and faculty from around the world
    met somewhere in Latin America to build bridges between education and the sciences of the mind
    and brain. These are the websites of those schools, recovered from the Internet Archive.</p>
  </div>
  {constellation(pts)}
</header>

<main>
  <ol class="editions" aria-label="Editions">{''.join(rows)}
  </ol>

  <section class="early">
    <h2>Before the yearly sites</h2>
    <ul>{early}</ul>
  </section>

  <section class="about">
    <h2>About this archive</h2>
    <p>The original sites at laschool4education.com went offline, and the main domain now belongs
    to someone else. Everything here was rebuilt from snapshots saved by the
    <a href="https://web.archive.org/web/*/laschool4education.com*">Wayback Machine</a> between 2009 and 2020.
    Links were rewritten to work locally, so the pages look the way they did, forms and searches excepted.</p>
    <p>Some pages and photos were never captured. If a page is missing, its link opens the
    Internet Archive's copy instead. If you have photos, programs or posters from any school,
    please add them to this archive.</p>
  </section>
</main>
<footer><p>LASchool, 2011–2018. Funded by the James S. McDonnell Foundation.</p></footer>
<script>
  // Draw the route once, when the page opens.
  document.documentElement.classList.add('js');
</script>
</body>
</html>
"""
    with open(os.path.join(SITE, "index.html"), "w") as f:
        f.write(HEAD.format(title="LASchool archive, 2011–2018", css="assets/hub.css") + body)


def build_gallery(year, raw_key, out, place, country, photos):
    figs = "".join(
        f'<figure><a href="../{href(out, p["local"])}"><img loading="lazy" src="../{href(out, p["local"])}" '
        f'alt=""></a><figcaption>{html.escape(os.path.basename(p["local"]))}</figcaption></figure>'
        for p in photos
    )
    body = f"""<header class="gallery-head">
  <p class="eyebrow"><a href="../index.html">LASchool archive</a></p>
  <h1>{year}<span class="where-inline">{html.escape(place)}, {html.escape(country)}</span></h1>
  <p class="lede">Every image recovered from the {year} website ({len(photos)} in total).
  Select one to open it at full size, or <a href="../{href(out, 'index.html')}">open the {year} site</a>.</p>
</header>
<main class="grid">{figs}</main>
</body>
</html>
"""
    os.makedirs(os.path.join(SITE, "photos"), exist_ok=True)
    with open(os.path.join(SITE, "photos", f"{year}.html"), "w") as f:
        f.write(HEAD.format(title=f"LASchool {year} photos", css="../assets/hub.css") + body)


def main():
    stats = {}
    for (year, raw_key, out, place, country, *_rest) in EDITIONS:
        photos = photos_for(raw_key, out)
        mp = os.path.join(RAW, raw_key, "manifest.json")
        man = json.load(open(mp)) if os.path.exists(mp) else {}
        pages = sum(1 for r in man.values() if r.get("ok") and "html" in r.get("mimetype", ""))
        stats[raw_key] = (pages, len(photos))
        if photos:
            build_gallery(year, raw_key, out, place, country, photos)
    build_index(stats)
    open(os.path.join(SITE, ".nojekyll"), "w").close()
    for k, v in stats.items():
        print(k, "pages=%d photos=%d" % v)


if __name__ == "__main__":
    main()
