#!/usr/bin/env python3
"""Build the landing page (docs/index.html) and per-edition photo galleries (docs/photos/)."""
import hashlib
import html
import json
import os
import re
import shutil
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
SITE = os.path.join(ROOT, "docs")
STATS = os.path.join(ROOT, "data", "hub_stats.json")

# Facts below are taken from the recovered pages of each edition.
EDITIONS = [
    dict(year="2011", nth="1st", place="San Pedro de Atacama", country="Chile", dates="7–18 March 2011",
         host="Centro de Investigación Avanzada en Educación, Universidad de Chile"),
    dict(year="2012", nth="2nd", place="El Calafate, Patagonia", country="Argentina", dates="5–16 March 2012",
         host="Laboratorio de Neurociencia Integrativa, Universidad de Buenos Aires"),
    dict(year="2013", nth="3rd", place="Itacaré, Bahia", country="Brazil", dates="4–15 March 2013",
         host="Brain Institute of the Federal University of Rio Grande do Norte and the Brazilian Society "
              "for Neuroscience and Behavior"),
    dict(year="2014", nth="4th", place="Punta del Este", country="Uruguay", dates="10–22 March 2014",
         host="Centro de Investigación Básica en Psicología, Facultad de Ciencias and Núcleo Interdisciplinario "
              "en Ciencias Cognitivas, Universidad de la República"),
    dict(year="2015", nth="5th", place="San Pedro de Atacama", country="Chile", dates="9–19 March 2015",
         host="Cognitive Neuroscience Laboratory, Pontificia Universidad Católica de Chile"),
    dict(year="2016", nth="6th", place="Buenos Aires", country="Argentina", region="Estancia outside the city",
         dates="7–18 March 2016",
         host="Neuroscience Laboratory, Universidad Torcuato Di Tella"),
    dict(year="2018", nth="7th", place="Termas El Corazón", country="Chile", dates="17–22 June 2018",
         host="Cognitive Neuroscience Laboratory, Pontificia Universidad Católica de Chile"),
]
for e in EDITIONS:
    e.setdefault("raw", e["year"])
    e.setdefault("out", e["year"])

# The 2015 website's Gallery page has one section per earlier school ("Atacama 2011",
# "Calafate 2012", ...). Show those photos with the school they belong to.
GALLERY_2015 = os.path.join(RAW, "2015", "files", "gallery", "index.html")


def _borrowed_map():
    if not os.path.exists(GALLERY_2015):
        return {}
    t = open(GALLERY_2015, encoding="utf-8", errors="replace").read()
    out = {}
    for part in re.split(r"<h2[^>]*>", t)[1:]:
        m = re.search(r"(20\d\d)\s*$", re.sub(r"<[^>]+>", "", part.split("</h2>")[0]).strip())
        if not m:
            continue
        for src in re.findall(r'(?:href|src)="([^"]+\.(?:jpe?g|png))"', part, re.I):
            out[WP_SIZE.sub("", src.split("/")[-1]).lower()] = m.group(1)
    return out

LOGO_SRC = ("2012", "sites/2012.laschool4education.com/files/sky_logo.png")

IMG = re.compile(r"\.(jpe?g|png|gif|webp)$", re.I)
SKIP_IMG = re.compile(
    r"(/themes/|/plugins/|wp-includes|/misc/|/modules/|/libjs|/imag/|/images/(bg|icon|btn|bullet)|"
    r"sponsor|banner|favicon|sprite|spacer|loader|loading|arrow|icon|button|logo|emoji|"
    r"/_external/[^/]*(facebook|twitter))",
    re.I,
)
WP_SIZE = re.compile(r"-\d{2,4}x\d{2,4}(?=\.\w+$)")
NEW_TAB = 'target="_blank" rel="noopener"'
EXT = '<span class="ext" aria-hidden="true"> ↗</span>'


def manifest(raw_key):
    mp = os.path.join(RAW, raw_key, "manifest.json")
    return json.load(open(mp)) if os.path.exists(mp) else {}


def borrowed_owner(local):
    if "wp-content/uploads" not in local:
        return None
    return BORROWED.get(WP_SIZE.sub("", local.split("/")[-1]).lower())


BORROWED = {}


CONTRIB = os.path.join(ROOT, "contributions")  # contributions/<year>/<photo>, added by participants


def contributed(year):
    """Copy photos from contributions/<year>/ into docs/contributed/<year>/."""
    src = os.path.join(CONTRIB, year)
    if not os.path.isdir(src):
        return []
    dst = os.path.join(SITE, "contributed", year)
    os.makedirs(dst, exist_ok=True)
    out = []
    for name in sorted(os.listdir(src)):
        if IMG.search(name):
            shutil.copyfile(os.path.join(src, name), os.path.join(dst, name))
            out.append(("contributed", {"local": f"{year}/{name}"}))
    return out


def photos_for(year):
    """(site folder, record) for every photo of this school: contributed, own and borrowed."""
    own = [(year, r) for r in _photos(year) if borrowed_owner(r["local"]) is None]
    lent = [("2015", r) for r in _photos("2015") if borrowed_owner(r["local"]) == year] if year != "2015" else []
    return contributed(year) + own + lent


def _photos(raw_key):
    picks = {}
    for r in manifest(raw_key).values():
        loc = r.get("local", "")
        if not r.get("ok") or not IMG.search(loc) or SKIP_IMG.search(loc) or r.get("size", 0) < 12000:
            continue
        # Prefer the full-size WordPress upload over its resized variants.
        key = WP_SIZE.sub("", loc).lower()
        cur = picks.get(key)
        if cur is None or (WP_SIZE.search(cur["local"]) and not WP_SIZE.search(loc)) or (
                bool(WP_SIZE.search(cur["local"])) == bool(WP_SIZE.search(loc)) and r["size"] > cur["size"]):
            picks[key] = r
    return sorted(picks.values(), key=lambda r: r["local"])


def href(*parts):
    return urllib.parse.quote("/".join(parts), safe="/=_.-~")


def esc(s):
    return html.escape(s, quote=True)


HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="Recovered websites of the Latin American School for Education, Cognitive and Neural Sciences, 2011–2018.">
<link rel="icon" href="{root}assets/logo.png">
<link rel="stylesheet" href="{root}assets/hub.css?v={css_version}">
</head>
<body>
"""


GALLERY_YEARS = []  # filled in main(): years that have a photo gallery

MENU_SCRIPT = """<script>
// Menu dropdowns: only one open at a time; close on outside click or Escape.
document.querySelectorAll('.menu details').forEach(function (d) {
  d.addEventListener('toggle', function () {
    if (d.open) document.querySelectorAll('.menu details[open]').forEach(function (o) { if (o !== d) o.open = false; });
  });
});
document.addEventListener('click', function (ev) {
  document.querySelectorAll('.menu details[open]').forEach(function (d) { if (!d.contains(ev.target)) d.open = false; });
});
document.addEventListener('keydown', function (ev) {
  if (ev.key === 'Escape') document.querySelectorAll('.menu details[open]').forEach(function (d) { d.open = false; });
});
</script>"""


def css_version():
    """Fingerprint of the stylesheet, so browsers fetch it again whenever it changes."""
    return hashlib.md5(open(os.path.join(SITE, "assets", "hub.css"), "rb").read()).hexdigest()[:8]


def masthead(root, current="home"):
    """The coral bar: logo and name, then the menus. It stays at the top while scrolling."""
    home = f"{root}index.html"

    def cur(name):
        return ' aria-current="page"' if name == current else ""

    def drop(label, items):
        lis = "".join(f"<li>{a}</li>" for a in items)
        return (f'<li><details><summary{cur(label.lower())}>{label}</summary>'
                f'<ul class="drop">{lis}</ul></details></li>')

    editions = [f'<a href="{home}#editions"><strong>All editions</strong></a>'] + [
        f'<a href="{root}{href(e["out"], "index.html")}" {NEW_TAB}><span class="y">{e["year"]}</span> '
        f'{esc(e["place"].partition(", ")[0])}{EXT}</a>' for e in EDITIONS]
    people = [f'<a href="{root}people.html"><strong>Everyone</strong></a>'] + [
        f'<a href="{root}people.html#y{e["year"]}"><span class="y">{e["year"]}</span> '
        f'{esc(e["place"].partition(", ")[0])}</a>' for e in EDITIONS] + [
        f'<a href="{home}#participants">Numbers and countries</a>']
    photos = [f'<a href="{root}photos/{y}.html"><span class="y">{y}</span> '
              f'{esc(next(e["place"] for e in EDITIONS if e["year"] == y).partition(", ")[0])}</a>'
              for y in GALLERY_YEARS]
    menu = (drop("Editions", editions) + drop("People", people) + drop("Photos", photos)
            + f'<li><a href="{home}#history">History</a></li>'
            + f'<li><a href="{home}#archive">About</a></li>')
    back = ""
    if current != "home":
        back = f'\n<p class="crumb"><a href="{home}">← Back to all editions</a></p>'
    return f"""<nav class="bar" aria-label="LASchool archive">
  <div class="bar-in">
    <a href="{home}" class="brand">
      <img src="{root}assets/logo.png" alt="" width="42" height="40">
      <span class="words"><span class="name">LASchool archive</span>
      <span class="span">Latin American School for Education, Cognitive and Neural Sciences · 2011–2018</span></span>
    </a>
    <ul class="menu">{menu}</ul>
  </div>
</nav>{back}
"""


def participants_section(st):
    """Per-edition participant counts and student countries, from data/hub_stats.json."""
    if not st:
        return ""
    rows = []
    for e in EDITIONS:
        y = st["years"].get(e["year"], {})

        def cell(k):
            v = y.get(k)
            return "–" if v in (None, 0) else str(v)
        rows.append(f'<tr><th scope="row">{e["year"]}</th><td>{esc(e["place"])}</td>'
                    f'<td class="n">{cell("students")}</td><td class="n">{cell("faculty")}</td>'
                    f'<td class="n">{cell("student_countries")}</td><td class="note">{esc(y.get("note", ""))}</td></tr>')
    clist = "".join(f"<li>{esc(c)} <span>{n}</span></li>" for c, n in st.get("countries", []))
    return f"""
<section id="participants" class="section">
  <h2>Participants</h2>
  <p class="lead">{esc(st.get("summary", ""))}</p>
  <div class="table-wrap">
  <table>
    <thead><tr><th scope="col">Year</th><th scope="col">Place</th><th scope="col" class="n">Students</th>
    <th scope="col" class="n">Faculty</th><th scope="col" class="n">Student countries</th><th scope="col">Notes</th></tr></thead>
    <tbody>{"".join(rows)}</tbody>
  </table>
  </div>
  <p class="small">{esc(st.get("caption", ""))} <a href="people.html">See everyone who took part</a></p>
  {f'<h3>Where the students came from</h3><p class="small">{esc(st.get("countries_caption", ""))}</p><ul class="countries">{clist}</ul>' if clist else ""}
</section>"""


def figures(st):
    items = [("7", "schools"), ("4", "host countries")]
    if st:
        items += [(str(st["unique_students"]), "students"), (str(st["unique_faculty"]), "faculty"),
                  (str(st["countries_total"]), "student countries")]
    lis = "".join(f"<li><strong>{n}</strong> {label}</li>" for n, label in items)
    return f'<ul class="figures" aria-label="The series in numbers">{lis}</ul>'


def totals_sentence(st):
    if not st:
        return ""
    return (f" Across the seven schools, {st['unique_students']} students and {st['unique_faculty']} faculty "
            f"took part.")


def build_index(stats, st):
    cards = []
    for e in EDITIONS:
        y, out = e["year"], e["out"]
        built = os.path.exists(os.path.join(SITE, out, "index.html"))
        n_pages, n_photos = stats[y]
        city, _, region = e["place"].partition(", ")
        region = e.get("region", region)
        if built:
            url = href(out, "index.html")
            links = f'<a class="visit" href="{url}" {NEW_TAB}>Website{EXT}</a>'
            if st and st["years"].get(y, {}).get("students"):
                links += f'<a href="people.html#y{y}">People</a>'
            if n_photos:
                links += f'<a href="photos/{y}.html" title="{n_photos} photo{"s" if n_photos != 1 else ""}">Photos</a>'
        else:
            links = '<span class="pending">Still being recovered</span>'
        cards.append(f"""
    <li class="card">
      <p class="kicker">{y} · {e["nth"]} school</p>
      <h3 class="city">{esc(city)}</h3>
      <p class="country">{esc(e["country"])}{f'<span class="region">{esc(region)}</span>' if region else ""}</p>
      <p class="dates">{esc(e["dates"])}</p>
      <p class="links">{links}</p>
    </li>""")

    def early(out, text):
        if os.path.exists(os.path.join(SITE, out, "index.html")):
            return f' <a href="{href(out, "index.html")}" {NEW_TAB}>{text}{EXT}</a>'
        return ""

    body = f"""{masthead("")}
<main>
<section id="editions" class="editions">
  <p class="intro">Seven schools in Latin America on research about the mind, the brain and education.
  The original websites, rebuilt from the Internet Archive, open in a new tab.</p>
  <ol class="cards">{"".join(cards)}
  </ol>
</section>

{figures(st)}

<section id="history" class="section">
  <h2>History</h2>
  <ol class="timeline">
    <li><span class="when">2007</span><p>Scientists interested in the barrier between brain research and
    education meet in Santiago de Chile. The meeting produces the Santiago Declaration, which inspires the
    LASchool series.</p></li>
    <li><span class="when">2010</span><p>The James S. McDonnell Foundation and the Center for Advanced Research
    in Education of the Universidad de Chile found the school. A first school is announced for San Pedro de
    Atacama in March 2010; it takes place a year later.{early("2010", "See the first website")}</p></li>
    <li><span class="when">2011</span><p>The first school is held at Hotel Kunza in San Pedro de Atacama,
    organized by Marcela Peña, Sidarta Ribeiro and Mariano Sigman. More than thirty faculty present their
    research, and students write the first round of research project proposals.</p></li>
    <li><span class="when">2012</span><p>The school moves to Patagonia, at Hotel Alto Calafate in El Calafate,
    Argentina, organized with the Laboratorio de Neurociencia Integrativa of the Universidad de Buenos Aires.{early("2012-announcement", "See the announcement page")}</p></li>
    <li><span class="when">2013</span><p>Itacaré, on the coast of Bahia, hosts the third school, organized with the Brain
    Institute of the Federal University of Rio Grande do Norte and the Brazilian Society for Neuroscience
    and Behavior.</p></li>
    <li><span class="when">2014</span><p>Punta del Este, Uruguay, hosts the fourth school, organized with the
    Universidad de la República. The program includes an open day with Plan Ceibal.</p></li>
    <li><span class="when">2015</span><p>The school returns to San Pedro de Atacama, at Hotel Cumbres, organized by
    the Cognitive Neuroscience Laboratory of the Pontificia Universidad Católica de Chile.</p></li>
    <li><span class="when">2016</span><p>The sixth school is held at a countryside estancia about 70 km from
    Buenos Aires, organized by the Universidad Torcuato Di Tella.</p></li>
    <li><span class="when">2018</span><p>The seventh school takes place at Termas El Corazón, in the Chilean
    Andes.{totals_sentence(st)}</p></li>
  </ol>
</section>
{participants_section(st)}
<section id="archive" class="section">
  <h2>About the archive</h2>
  <p>Every page here was rebuilt from snapshots saved by the
  <a href="https://web.archive.org/web/*/laschool4education.com*" {NEW_TAB}>Internet Archive's Wayback Machine</a>
  between 2009 and 2020. Links were rewritten so each website works on its own. Forms, logins and
  search no longer work.</p>
  <p>Some pages and many photos were never saved. For 2012, only the Journal Club groups survive,
  not the full student list. Links to
  missing pages open the Internet Archive's copy instead. If you have photos, programs, posters or
  project reports from any school, please
  <a href="https://github.com/LASchool-Archive/laschool-archive.github.io/blob/main/CONTRIBUTING.md" {NEW_TAB}>add them to the archive</a>.</p>
</section>
</main>
<footer class="foot">
  <p>LASchool, 2011–2018. Funded by the James S. McDonnell Foundation.</p>
</footer>
{MENU_SCRIPT}
</body>
</html>
"""
    with open(os.path.join(SITE, "index.html"), "w") as f:
        f.write(HEAD.format(css_version=css_version(), title="LASchool archive, 2011–2018", root="") + body)


def build_people(rosters):
    """One section per school listing students and faculty, as recorded on that year's website."""
    secs = []
    for e in EDITIONS:
        r = rosters.get(e["year"])
        if not r:
            continue

        def plist(people):
            items = []
            for p in sorted(people, key=lambda p: p["name"].split()[-1].lower() if p["name"] else ""):
                c = p.get("country")
                c = " / ".join(c) if isinstance(c, list) else (c or "")
                aff = p.get("affiliation") or ""
                detail = " · ".join(x for x in (aff, c) if x)
                items.append(f'<li><span class="pname">{esc(p["name"])}</span>'
                             + (f'<span class="pdetail">{esc(detail)}</span>' if detail else "") + "</li>")
            return "".join(items)
        note = ""
        if e["year"] == "2012":
            note = ('<p class="small">No student list was saved for 2012. These names come from the '
                    'Journal Club groups on the 2012 website.</p>')
        secs.append(f"""
<section class="section people" id="y{e["year"]}">
  <h2><span class="year">{e["year"]}</span> {esc(e["place"])}, {esc(e["country"])}</h2>
  {note}
  <div class="cols">
    <div><h3>Students <span class="count">{len(r["students"])}</span></h3><ul class="plist">{plist(r["students"])}</ul></div>
    <div><h3>Faculty <span class="count">{len(r["faculty"])}</span></h3><ul class="plist">{plist(r["faculty"])}</ul></div>
  </div>
</section>""")
    nav = "".join(f'<a href="#y{e["year"]}">{e["year"]}</a>' for e in EDITIONS if e["year"] in rosters)
    body = f"""{masthead("", current="people")}
<main>
<section class="intro">
  <p>Students and faculty of each school, as listed on that year's website.</p>
  <nav class="years" aria-label="Jump to a year">{nav}</nav>
  <p class="small">Names, institutions and countries are copied from the archived pages, so some details
  may be incomplete or out of date. To correct an entry, please
  <a href="https://github.com/LASchool-Archive/laschool-archive.github.io/issues" {NEW_TAB}>open an issue</a>.</p>
</section>
{"".join(secs)}
</main>
<footer class="foot"><p><a href="index.html">← Back to all editions</a></p></footer>
{MENU_SCRIPT}
</body>
</html>
"""
    with open(os.path.join(SITE, "people.html"), "w") as f:
        f.write(HEAD.format(css_version=css_version(), title="LASchool participants, 2011–2018", root="") + body)


def build_gallery(e, photos, gallery_years):
    y, out = e["year"], e["out"]
    figs = "".join(
        f'<li><a href="../{href(folder, p["local"])}" {NEW_TAB}><img loading="lazy" src="../{href(folder, p["local"])}" alt=""></a></li>'
        for folder, p in photos
    )
    lent = sum(1 for folder, _ in photos if folder == "2015" and out != "2015")
    shared = sum(1 for folder, _ in photos if folder == "contributed")
    lent_note = (f" {lent} of them were found in the gallery of the 2015 website." if lent else "")
    if shared:
        lent_note += f" {shared} {'were' if shared != 1 else 'was'} shared by participants."
    others = "".join(
        f'<a href="{g}.html"{" aria-current=\"page\"" if g == y else ""}>{g}</a>' for g in gallery_years)
    body = f"""{masthead("../", current="photos")}
<main>
<section class="gallery-head">
  <nav class="years" aria-label="Photos by year">{others}</nav>
  <p class="kicker">{e["nth"]} school</p>
  <h1><span class="year">{y}</span> {esc(e["place"])}, {esc(e["country"])}</h1>
  <p>Every photo recovered from the {y} school ({len(photos)} in total).{lent_note} Select a photo to open it at full size,
  or <a href="../{href(out, "index.html")}" {NEW_TAB}>visit the {y} website{EXT}</a>.</p>
</section>
<ul class="gallery">{figs}</ul>
</main>
<footer class="foot"><p><a href="../index.html">← Back to all editions</a></p></footer>
{MENU_SCRIPT}
</body>
</html>
"""
    os.makedirs(os.path.join(SITE, "photos"), exist_ok=True)
    with open(os.path.join(SITE, "photos", f"{y}.html"), "w") as f:
        f.write(HEAD.format(css_version=css_version(), title=f"LASchool {y} photos", root="../") + body)


def main():
    os.makedirs(os.path.join(SITE, "assets"), exist_ok=True)
    shutil.rmtree(os.path.join(SITE, "contributed"), ignore_errors=True)  # rebuilt from contributions/
    shutil.copyfile(os.path.join(RAW, LOGO_SRC[0], "files", LOGO_SRC[1]), os.path.join(SITE, "assets", "logo.png"))
    BORROWED.update(_borrowed_map())
    st = json.load(open(STATS)) if os.path.exists(STATS) else None
    stats, photos = {}, {}
    for e in EDITIONS:
        photos[e["year"]] = photos_for(e["year"])
        pages = sum(1 for r in manifest(e["raw"]).values() if r.get("ok") and "html" in r.get("mimetype", ""))
        stats[e["year"]] = (pages, len(photos[e["year"]]))
    gallery_years = [y for y, ph in photos.items() if ph]
    GALLERY_YEARS[:] = gallery_years
    for e in EDITIONS:
        if photos[e["year"]]:
            build_gallery(e, photos[e["year"]], gallery_years)
    build_index(stats, st)
    rp = os.path.join(ROOT, "data", "rosters.json")
    if os.path.exists(rp):
        build_people(json.load(open(rp)))
    open(os.path.join(SITE, ".nojekyll"), "w").close()
    for k, v in stats.items():
        print(k, "pages=%d photos=%d" % v)


if __name__ == "__main__":
    main()
