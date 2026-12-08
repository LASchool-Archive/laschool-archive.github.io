#!/usr/bin/env python3
"""Extract LASchool participant rosters (students / faculty / organizers) per
edition from the recovered Wayback HTML in raw/<edition>/, and write
data/rosters.json and data/stats.json.

Run with:  python3 -I scripts/extract_rosters.py

Only local files are read (no network).  Downloaded HTML is treated as data:
it is parsed with regular expressions, never executed.

Country policy (per person):
  * "nationality"            the page has an explicit Nationality column (2011)
  * "country_field"          the page has an explicit "Country:" field (2014);
                             appears to be the country of the institution
  * "profile_country"        a bare country line on the 2015 student profile
                             pages (unlabelled; looks like nationality/origin)
  * "affiliation"            a place name (country, unambiguous city / state /
                             province) is written in the affiliation text
  * "affiliation_institution" affiliation names an institution from the small
                             curated INSTITUTION_COUNTRY table below
  * null                     unknown -- never guessed
"""
import html
import json
import os
import re
import sys
import unicodedata
from collections import OrderedDict, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
OUT = os.path.join(ROOT, "data")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
_manifests = {}


def manifest(ed):
    if ed not in _manifests:
        p = os.path.join(RAW, ed, "manifest.json")
        _manifests[ed] = json.load(open(p)) if os.path.exists(p) else {}
    return _manifests[ed]


def page(ed, url):
    """Return (html, url) for a manifest URL key, or (None, url)."""
    m = manifest(ed)
    v = m.get(url)
    if not v or not v.get("ok") or not v.get("local"):
        return None, url
    p = os.path.join(RAW, ed, "files", v["local"])
    if not os.path.exists(p):
        return None, url
    return open(p, "rb").read().decode("utf-8", "replace"), url


def clean(s):
    if s is None:
        return None
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = re.sub(r"<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("​", "").replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def fold(s):
    return strip_accents(s).lower()


def text_of(h):
    h = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1\s*>", " ", h)
    return clean(h)


# --------------------------------------------------------------------------
# countries
# --------------------------------------------------------------------------
# canonical English name -> variants (folded, i.e. lowercase w/o accents).
COUNTRIES = {
    "Argentina": ["argentina", "argentine", "argentinian", "argentinean"],
    "Australia": ["australia", "australian"],
    "Austria": ["austria", "austrian"],
    "Belgium": ["belgium", "belgian"],
    "Bolivia": ["bolivia", "bolivian"],
    "Brazil": ["brazil", "brasil", "brazilian", "brasileira", "brasileiro"],
    "Bulgaria": ["bulgaria", "bulgarian"],
    "Cameroon": ["cameroon", "cameroonian"],
    "Canada": ["canada", "canadian"],
    "Chile": ["chile", "chilean", "chilena", "chileno"],
    "China": ["china", "chinese"],
    "Colombia": ["colombia", "colombian", "colombiana", "colombiano"],
    "Costa Rica": ["costa rica", "costarican", "costa rican", "costarricense"],
    "Cuba": ["cuba", "cuban", "cubana", "cubano"],
    "Czech Republic": ["czech republic", "czech"],
    "Denmark": ["denmark", "danish"],
    "Dominican Republic": ["dominican republic", "republica dominicana"],
    "Ecuador": ["ecuador", "ecuadorian"],
    "Finland": ["finland", "finnish"],
    "France": ["france", "french"],
    "Germany": ["germany", "german", "deutschland"],
    "Greece": ["greece", "greek"],
    "Hungary": ["hungary", "hungarian"],
    "India": ["india", "indian"],
    "Ireland": ["ireland", "irish"],
    "Israel": ["israel", "israeli"],
    "Italy": ["italy", "italia", "italian"],
    "Japan": ["japan", "japanese"],
    "Mexico": ["mexico", "mexican", "mexicana", "mexicano"],
    "Netherlands": ["netherlands", "the netherlands", "holland", "dutch"],
    "New Zealand": ["new zealand"],
    "Norway": ["norway", "norwegian"],
    "Paraguay": ["paraguay", "paraguayan"],
    "Peru": ["peru", "peruvian", "peruana", "peruano"],
    "Philippines": ["philippines", "filipino", "filipina"],
    "Poland": ["poland", "polish"],
    "Portugal": ["portugal", "portuguese"],
    "Romania": ["romania", "romanian"],
    "Russia": ["russia", "russian"],
    "Serbia": ["serbia", "serbian"],
    "Slovenia": ["slovenia", "slovenian"],
    "South Africa": ["south africa", "south african"],
    "South Korea": ["south korea", "korea", "korean", "republic of korea"],
    "Spain": ["spain", "espana", "spanish"],
    "Sweden": ["sweden", "swedish"],
    "Switzerland": ["switzerland", "swiss"],
    "Turkey": ["turkey", "turkish"],
    "United Kingdom": ["united kingdom", "uk", "u.k.", "england", "scotland",
                       "wales", "british"],
    "United States": ["usa", "u.s.a.", "united states", "united states of america",
                      "us", "american"],
    "Uruguay": ["uruguay", "uruguayan", "uruguaya", "uruguayo"],
    "Venezuela": ["venezuela", "venezuelan"],
}
_VARIANT = {}
for _c, _vs in COUNTRIES.items():
    for _v in _vs:
        _VARIANT[_v] = _c


def norm_country_token(tok):
    t = fold(tok).strip(" .;:,()")
    t = re.sub(r"\s+", " ", t)
    return _VARIANT.get(t)


def norm_country_field(raw):
    """Normalize an explicit nationality/country field.

    Returns (country, unrecognized_parts): country is a str, a list (dual) or
    None."""
    if raw is None:
        return None, []
    r = raw.strip()
    if not r or r == "-":
        return None, []
    whole = norm_country_token(r)
    if whole:
        return whole, []
    parts = [p for p in re.split(r"\s*(?:/|&|,|;|\band\b|\by\b|\be\b)\s*", r) if p.strip()]
    out, bad = [], []
    for p in parts:
        c = norm_country_token(p)
        if c:
            if c not in out:
                out.append(c)
        else:
            bad.append(p)
    if bad or not out:
        return None, bad or [r]
    return (out[0] if len(out) == 1 else out), []


# Place names that, when written in an affiliation, identify one country.
# Applied on folded text with word boundaries.  Deliberately excludes
# ambiguous names (Cambridge, London, Cordoba, Santiago, Georgia, Natal,
# Salvador, Concepcion, Oxford (bare), ...).
PLACES = [
    # multi-word / disambiguating first
    ("new mexico", "United States"), ("new york", "United States"),
    ("new jersey", "United States"), ("north dakota", "United States"),
    ("los angeles", "United States"), ("san diego", "United States"),
    ("san francisco", "United States"), ("st. louis", "United States"),
    ("saint louis", "United States"), ("st louis", "United States"),
    ("urbana-champaign", "United States"), ("urbana champaign", "United States"),
    ("santiago de compostela", "Spain"), ("santiago de chile", "Chile"),
    ("porto alegre", "Brazil"), ("rio de janeiro", "Brazil"),
    ("rio grande do norte", "Brazil"), ("rio grande do sul", "Brazil"),
    ("minas gerais", "Brazil"), ("belo horizonte", "Brazil"),
    ("sao paulo", "Brazil"), ("santa catarina", "Brazil"),
    ("buenos aires", "Argentina"), ("mar del plata", "Argentina"),
    ("british columbia", "Canada"), ("tel aviv", "Israel"),
    ("university of oxford", "United Kingdom"),
    ("university of cambridge", "United Kingdom"),
    ("university of london", "United Kingdom"),
    ("university college london", "United Kingdom"),
    ("university of st andrews", "United Kingdom"),
    ("university of hertfordshire", "United Kingdom"),
    ("durham university", "United Kingdom"),
    ("university of porto", "Portugal"), ("universidade do porto", "Portugal"),
    ("frankfurt am main", "Germany"),
    ("uc berkeley", "United States"), ("uc davis", "United States"),
    ("uc san diego", "United States"), ("uc irvine", "United States"),
    ("ucla", "United States"), ("penn state", "United States"),
    ("university of athens", "Greece"), ("pavia", "Italy"),
    # single-word places
    ("california", "United States"), ("illinois", "United States"),
    ("arizona", "United States"), ("delaware", "United States"),
    ("wisconsin", "United States"), ("pennsylvania", "United States"),
    ("michigan", "United States"), ("minnesota", "United States"),
    ("indiana", "United States"), ("massachusetts", "United States"),
    ("maryland", "United States"), ("virginia", "United States"),
    ("utah", "United States"), ("texas", "United States"),
    ("washington", "United States"), ("chicago", "United States"),
    ("pittsburgh", "United States"), ("boston", "United States"),
    ("riverside", None),  # ambiguous on its own; handled via california
    ("ontario", "Canada"), ("quebec", "Canada"), ("montreal", "Canada"),
    ("toronto", "Canada"), ("vancouver", "Canada"),
    ("bahia", "Brazil"), ("ceara", "Brazil"), ("campinas", "Brazil"),
    ("brasilia", "Brazil"), ("quilmes", "Argentina"), ("comahue", "Argentina"),
    ("montevideo", "Uruguay"), ("valparaiso", "Chile"),
    ("guadalajara", "Mexico"), ("guayaquil", "Ecuador"), ("cuenca", None),
    ("paris", "France"), ("grenoble", "France"), ("amiens", "France"),
    ("picardie", "France"), ("trieste", "Italy"), ("padova", "Italy"),
    ("padua", "Italy"), ("trento", "Italy"), ("ferrara", "Italy"),
    ("budapest", "Hungary"), ("barcelona", "Spain"), ("madrid", "Spain"),
    ("tubingen", "Germany"), ("tuebingen", "Germany"), ("berlin", "Germany"),
    ("munich", "Germany"), ("munchen", "Germany"), ("bremen", "Germany"),
    ("lisbon", "Portugal"), ("amsterdam", "Netherlands"),
    ("nijmegen", "Netherlands"), ("stockholm", "Sweden"), ("helsinki", "Finland"),
    ("jyvaskyla", "Finland"), ("seoul", "South Korea"), ("jerusalem", "Israel"),
    ("hyderabad", None), ("bombay", "India"), ("zhejiang", "China"),
    ("bern", "Switzerland"), ("neuchatel", "Switzerland"),
    ("ploiesti", "Romania"),
]

# Curated institutions whose country is unambiguous (and was so at the time
# of the editions, 2011-2018).  Kept separate from PLACES so the caller can
# exclude them ("strict" stats).
INSTITUTION_COUNTRY = [
    ("universidad de la republica", "Uruguay"), ("university of the republic", "Uruguay"),
    ("udelar", "Uruguay"), ("cibpsi", "Uruguay"),
    ("torcuato di tella", "Argentina"), ("conicet", "Argentina"),
    ("uba", "Argentina"), ("cemic", "Argentina"),
    ("unidad de neurobiologia aplicada", "Argentina"), ("ineco", "Argentina"),
    ("favaloro university", "Argentina"),
    ("inserm", "France"), ("cnrs", "France"), ("college de france", "France"),
    ("centre national de la recherche scientifique", "France"),
    ("irccs", "Italy"), ("icrea", "Spain"),
    ("english and foreign languages university", "India"),
    # US institutions (names do not contain a place name)
    ("harvard", "United States"), ("yale university", "United States"),
    ("stanford university", "United States"), ("massachusetts institute of technology", "United States"),
    ("mit", "United States"), ("duke university", "United States"),
    ("temple university", "United States"), ("carnegie mellon", "United States"),
    ("carnegie-mellon", "United States"), ("johns hopkins", "United States"),
    ("northwestern university", "United States"), ("vanderbilt university", "United States"),
    ("case western reserve", "United States"), ("colgate university", "United States"),
    ("purdue university", "United States"), ("claremont mckenna", "United States"),
    ("rutgers", "United States"), ("university of rochester", "United States"),
    ("brookings institution", "United States"), ("worcester polytechnic", "United States"),
    ("calvin college", "United States"), ("national institute for early education research", "United States"),
    ("mary institute and st. louis country day school", "United States"),
    ("neurospin", "France"), ("ecole normale superieure", "France"),
    ("upmc", "France"), ("universite pierre et marie curie", "France"),
    ("universite paris", "France"),
    ("sissa", "Italy"), ("scuola internazionale superiore di studi avanzati", "Italy"),
    ("international school for advanced studies", "Italy"),
    ("central european university", "Hungary"),
    ("eotvos lorand university", "Hungary"),
    ("hungarian academy of sciences", "Hungary"),
    ("basque center on cognition", "Spain"), ("bcbl", "Spain"),
    ("pompeu fabra", "Spain"), ("university of barcelona", "Spain"),
    ("champalimaud", "Portugal"), ("catholic university of portugal", "Portugal"),
    ("karolinska", "Sweden"),
    ("icmc/usp", "Brazil"), ("(usp)", "Brazil"), ("ufrn", "Brazil"),
    ("unifesp", "Brazil"), ("ufrj", "Brazil"), ("ufba", "Brazil"),
    ("unicamp", "Brazil"), ("universidade federal", "Brazil"),
    ("federal university of", "Brazil"), ("federal do abc", "Brazil"),
    ("mackenzie presbyterian university", "Brazil"),
    ("ben-gurion university", "Israel"), ("bar-ilan university", "Israel"),
    ("technion", "Israel"), ("hebrew university", "Israel"),
    ("pontificia universidad catolica del peru", "Peru"),
    ("pontifical catholic university of peru", "Peru"),
    ("universidad nacional autonoma de mexico", "Mexico"),
    ("cuban neuroscience", "Cuba"), ("havana university", "Cuba"),
    ("university of havana", "Cuba"),
    ("vrije universiteit amsterdam", "Netherlands"),
    ("donders institute", "Netherlands"),
    ("university of western ontario", "Canada"), ("western university", "Canada"),
    ("mcgill university", "Canada"),
    ("james s. mcdonnell foundation", "United States"),
    ("james s mcdonnell", "United States"), ("mcdonnell foundation", "United States"),
    ("us national science foundation", "United States"),
]


def _find(patterns, f):
    found = []
    work = " " + f + " "
    for pat, c in patterns:
        rx = r"(?<![a-z])" + re.escape(pat) + r"(?![a-z])"
        if re.search(rx, work):
            work = re.sub(rx, " # ", work)
            if c and c not in found:
                found.append(c)
    return found, work


_COUNTRY_RX = sorted(_VARIANT.items(), key=lambda kv: -len(kv[0]))
# variants that must not be matched inside free-text affiliations
_NO_FREE = {"us", "american", "french", "german", "spanish", "british", "indian",
            "polish", "turkish", "swiss", "danish", "irish", "greek", "korean",
            "chinese", "japanese", "italian", "portuguese", "dutch", "finnish",
            "swedish", "norwegian", "russian", "israeli"}


def country_from_affiliation(aff):
    """Return (country(str|list|None), basis, institution_only_countries)."""
    if not aff:
        return None, None, []
    f = fold(aff)
    found, work = _find(PLACES, f)
    # country names / demonyms written in the text
    for v, c in _COUNTRY_RX:
        if v in _NO_FREE:
            continue
        rx = r"(?<![a-z])" + re.escape(v) + r"(?![a-z])"
        if re.search(rx, work):
            work = re.sub(rx, " # ", work)
            if c not in found:
                found.append(c)
    # case-sensitive "US"/"USA"/"UK" tokens in the original text
    for tok, c in (("US", "United States"), ("USA", "United States"),
                   ("U.S.A.", "United States"), ("UK", "United Kingdom")):
        if re.search(r"(?<![A-Za-z])" + re.escape(tok) + r"(?![A-Za-z])", aff) and c not in found:
            found.append(c)
    # "German Institute ...", "German Science Foundation" (demonym + noun)
    if re.search(r"(?<![a-z])german (institute|science|center|centre)", f) and "Germany" not in found:
        found.append("Germany")
    inst, _ = _find(INSTITUTION_COUNTRY, f)
    inst_only = [c for c in inst if c not in found]
    allc = found + inst_only
    if not allc:
        return None, None, []
    basis = "affiliation_institution" if inst_only else "affiliation"
    return (allc[0] if len(allc) == 1 else allc), basis, inst_only


def person(name, affiliation=None, country=None, basis=None, **extra):
    name = re.sub(r"\s+", " ", (name or "")).strip()
    aff = affiliation if affiliation not in ("", "-") else None
    d = OrderedDict(name=name, affiliation=aff, country=country,
                    country_basis=basis if country else None)
    for k, v in extra.items():
        if v is not None:
            d[k] = v
    return d


def with_aff_country(name, aff, **extra):
    c, b, io = country_from_affiliation(aff)
    if io:
        extra["country_from_institution_table"] = io
    return person(name, aff, c, b, **extra)


# --------------------------------------------------------------------------
# per-edition extractors
# --------------------------------------------------------------------------
def ed2011():
    out = {"students": [], "faculty": [], "organizers": [], "sources": [], "notes": []}
    h, u = page("2011", "2011.laschool4education.com/?page=students")
    out["sources"].append(u)
    tbl = re.search(r'<table class="students".*?</table>', h, re.S).group(0)
    for tr in re.findall(r"<tr>(.*?)</tr>", tbl, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 4:
            continue
        name, aff, nat = clean(tds[1]), clean(tds[2]), clean(tds[3])
        c, bad = norm_country_field(nat)
        p = person(name, aff, c, "nationality", nationality_raw=nat)
        if bad:
            p["country_unparsed"] = nat
        out["students"].append(p)
    h, u = page("2011", "2011.laschool4education.com/?page=faculty")
    out["sources"].append(u)
    for blk in re.findall(r'<div id="professor-[^"]+" class="professor">(.*?)<p class="professor-bio"', h, re.S):
        name = clean(re.search(r"<h3>(.*?)</h3>", blk, re.S).group(1))
        if name.lower().startswith("xtra"):
            continue
        ps = re.findall(r"<p>(.*?)</p>", blk, re.S)
        aff = clean(ps[0]) if ps else None
        out["faculty"].append(with_aff_country(name, aff))
    out["notes"] = [
        "Students: complete table from ?page=students (Name | Affiliation | Nationality); "
        "country = stated nationality.",
        "The page says 'students from fifty-two different countries', but the table lists "
        "%d students with %d distinct nationalities; the claim is not supported by the "
        "archived roster." % (len(out["students"]), len({c for s in out["students"]
                                                       for c in flat_countries(s["country"])})),
        "Faculty: ?page=faculty has %d named profiles (a 35th index entry, 'Xtra_articles', "
        "is an admin placeholder and is excluded); the home page says 'Thirty five faculty "
        "presented their latest research'. Faculty country derived from affiliation text "
        "only when stated." % len(out["faculty"]),
        "Organizers: no organizer list page; home page message is signed by Marcela Pena, "
        "Sidarta Ribeiro and Mariano Sigman (not recorded as a roster).",
    ]
    return out


def drupal_views(h, name_cls="views-field-value-2", aff_cls="views-field-value-1"):
    rows = re.split(r'<div class="views-row ', h)[1:]
    res = []
    for r in rows:
        def f(cls):
            m = re.search(r'<div class="' + cls + r'">(.*?)</div>', r, re.S)
            if not m:
                return None
            return clean(re.sub(r"(?s)<label.*?</label>", "", m.group(1)))
        res.append((f(name_cls), f(aff_cls)))
    return res


def ed2012():
    out = {"students": [], "faculty": [], "organizers": [], "sources": [], "notes": []}
    h, u = page("2012", "2012.laschool4education.com/?q=views/faculty")
    out["sources"].append(u)
    for n, a in drupal_views(h):
        if n:
            out["faculty"].append(with_aff_country(n, a))
    h, u = page("2012", "2012.laschool4education.com/?q=node/37")
    out["sources"].append(u)
    seen = OrderedDict()
    jc_fac = set()
    for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", h, re.S):
        m = re.match(r"JC [A-Za-z]+ \d+ - ([^-–]+)", clean(dt))
        if m:
            jc_fac.add(m.group(1).strip())
        for nm in re.split(r"<br\s*/?>", dd):
            nm = clean(nm)
            if nm:
                seen.setdefault(re.sub(r"\s+", " ", nm), None)
    for nm in sorted(seen, key=lambda s: fold(s)):
        out["students"].append(person(nm))
    fac_names = {fold(p["name"]) for p in out["faculty"]}
    missing = sorted(n for n in jc_fac
                     if not any(same_person(n, p["name"]) for p in out["faculty"]))
    out["notes"] = [
        "Students: no student roster page was archived. Names are the union of the "
        "Journal Club group assignments (?q=node/37, 'Please check to which Journal Club were "
        "you assigned EACH day'); %d distinct names. No affiliation/country on that page, so "
        "country is null for all 2012 students." % len(out["students"]),
        "Faculty: ?q=views/faculty (%d profiles)." % len(out["faculty"]),
    ]
    if missing:
        out["notes"].append("Journal Club leaders not found by exact name in the faculty view: "
                            + ", ".join(missing) + " (may be name variants).")
    return out


def ed2013():
    out = {"students": [], "faculty": [], "organizers": [], "sources": [], "notes": []}
    h, u = page("2013", "2013.laschool4education.com/?q=views/alumni")
    out["sources"].append(u)
    empty = 0
    for n, a in drupal_views(h):
        if not n:
            empty += 1
            continue
        n2 = re.sub(r"^Dr\.? ", "", n)
        extra = {}
        if len(n2.split()) == 1:
            extra["name_incomplete"] = True
        out["students"].append(with_aff_country(n2, a, **extra))
    h, u = page("2013", "2013.laschool4education.com/?q=views/faculty")
    out["sources"].append(u)
    for n, a in drupal_views(h):
        if n:
            out["faculty"].append(with_aff_country(n, a))
    out["notes"] = [
        "Students: from the 2013 site's 'Alumni' view (?q=views/alumni), %d named profiles "
        "(+%d empty row). The view is not explicitly labelled '2013 students'; it is the only "
        "participant list on the 2013 site and its members largely do not overlap with the "
        "2011/2012 rosters, so it is treated as the 2013 student cohort. A few names "
        "(Severin Lions, Cecilia Calero, Marina Puglisi, Alejandro Vasquez, Silvia "
        "Benavides-Varela) also attended 2011/2012." % (len(out["students"]), empty),
        "Some names are incomplete on the page ('Muluh', 'Andreas' at TUM, 'Izabella' at "
        "Edumobi); kept as written and flagged name_incomplete. The 2015 'Ancient "
        "Participants' page lists them as 'Esau Ticha Muluh', 'Andreas Oberstainer' [sic] and "
        "'Izabella Edumobi'; 'Andreas' (TUM School of Education) is merged with 2015 student "
        "Andreas Obersteiner (TUM School of Education) for cross-edition counts.",
        "No nationality field: country derived from affiliation text where stated.",
        "Faculty: ?q=views/faculty (%d profiles)." % len(out["faculty"]),
    ]
    return out


def ed2014():
    out = {"students": [], "faculty": [], "organizers": [], "sources": [], "notes": []}
    h, u = page("2014", "2014.laschool4education.com/?q=students")
    out["sources"].append(u)
    blocks = re.findall(r'<div id="block-views-students_and_alumni-(block_\d+)".*?<h2 class="block-title">(.*?)</h2>(.*?)(?=<div id="block-|$)', h, re.S)
    counts = {}
    for bid, title, body in blocks:
        title = clean(title)
        role = "alumni (returning participant)" if title.lower().startswith("alumni") else None
        n = 0
        for li in re.findall(r'<li class="views-row.*?</li>', body, re.S):
            nm = clean(re.search(r'<div class="views-field-title">(.*?)</div>', li, re.S).group(1))
            am = re.search(r'<div class="views-field-field-profile-affiliation-value">(.*?)</div>', li, re.S)
            aff = clean(re.sub(r"(?s)<label.*?</label>", "", am.group(1))) if am else None
            cm = re.search(r'<div class="views-field-field-profile-country-value">(.*?)</div>', li, re.S)
            craw = clean(re.sub(r"(?s)<label.*?</label>", "", cm.group(1))) if cm else None
            c, bad = norm_country_field(craw)
            if c:
                p = person(nm, aff, c, "country_field", country_raw=craw, role=role)
            else:
                cc, b, io = country_from_affiliation(aff)
                p = person(nm, aff, cc, b, country_raw=craw or None, role=role,
                           country_from_institution_table=io or None)
                if bad and craw:
                    p["country_unparsed"] = craw
            out["students"].append(p)
            n += 1
        counts[title] = n
    h, u = page("2014", "2014.laschool4education.com/?q=faculty")
    out["sources"].append(u)
    main = h[h.find('view-display-id-page_1'):]
    main = main[:main.find('</ul>')]
    for li in re.findall(r'<li class="views-row.*?</li>', main, re.S):
        nm = clean(re.search(r'<div class="views-field-title">(.*?)</div>', li, re.S).group(1))
        am = re.search(r'<div class="views-field-field-profile-affiliation-value">(.*?)</div>', li, re.S)
        aff = clean(am.group(1)) if am else None
        out["faculty"].append(with_aff_country(nm, aff))
    h, u = page("2014", "2014.laschool4education.com/?q=organizers")
    out["sources"].append(u)
    body = h[h.find("Steering Comitee"):]
    sections = re.split(r"<h4>(.*?)</h4>", h)
    for i in range(1, len(sections), 2):
        role = clean(sections[i]).rstrip(":")
        for td in re.findall(r'<div class="views-field-title">(.*?)</div>\s*<div class="views-field-field-profile-affiliation-value">(.*?)</div>', sections[i + 1], re.S):
            nm, aff = clean(td[0]), clean(td[1])
            out["organizers"].append(with_aff_country(nm, aff, role=role))
    out["notes"] = [
        "Students: ?q=students has two blocks: %s. Both are recorded; returning alumni carry "
        "role='alumni (returning participant)'. The sidebar 'Confirmed speakers' list is "
        "faculty and is ignored." % ", ".join("'%s' (%d)" % kv for kv in counts.items()),
        "Country = the profile 'Country:' field, which appears to be the country of the "
        "current institution, not nationality (e.g. Pedro Pinheiro Chagas -> France). Where "
        "the field is empty, country is derived from affiliation text if stated.",
        "The 50 entries in the 'Students' block match the home page statement 'full "
        "scholarships for 50 students and over 40 researchers'.",
        "Faculty: ?q=faculty main list (%d)." % len(out["faculty"]),
        "Organizers: ?q=organizers (Steering Committee + Organizing Staff 2014).",
    ]
    return out


def ed2015():
    out = {"students": [], "faculty": [], "organizers": [], "sources": [], "notes": []}
    # profile pages (students + faculty) -> name -> (affiliation, last bold line)
    profiles = {}
    for k, v in manifest("2015").items():
        if not v.get("ok") or not v.get("local"):
            continue
        p = os.path.join(RAW, "2015", "files", v["local"])
        if not p.endswith(".html") or not os.path.exists(p):
            continue
        t = open(p, "rb").read().decode("utf-8", "replace")
        if "faculty-listing" not in t:
            continue
        m = re.search(r'<h2>(.*?)</h2>\s*<ul class="faculty-listing">(.*?)</ul>(.*?)<div class="col-md-2', t, re.S)
        if not m:
            continue
        side = re.search(r"<h3>(.*?)</h3>", t[m.end():])
        kind = "student" if side and "Student" in side.group(1) else "faculty"
        nm = clean(m.group(1))
        affs = [clean(a) for a in re.findall(r"<li><p>(.*?)</p></li>", m.group(2), re.S)]
        strongs = [clean(s) for s in re.findall(r"<strong>(.*?)</strong>", m.group(3), re.S)]
        strongs = [s for s in strongs if s]
        profiles.setdefault((kind, fold(nm)), (affs[0] if affs and affs[0] else None,
                                               strongs[-1] if strongs else None, k))
    def listing(url):
        h, u = page("2015", url)
        out["sources"].append(u)
        res = []
        for blk in re.findall(r'<div class="col-md-4  col-sm-4 faculty">(.*?)</div>\s*<!--</li>', h, re.S):
            nm = clean(re.search(r"<h5>(.*?)</h5>", blk, re.S).group(1))
            cm = re.search(r"<!--\s*<p>(.*?)</p>\s*-->", blk, re.S)
            res.append((nm, clean(cm.group(1)) if cm else None))
        return res
    used = []
    for nm, aff in listing("2015.laschool4education.com/students-2015/"):
        prof = profiles.get(("student", fold(nm)))
        if prof:
            used.append(prof[2])
        paff = aff or (prof[0] if prof else None)
        craw = prof[1] if prof else None
        c, bad = norm_country_field(craw) if craw else (None, [])
        if c:
            out["students"].append(person(nm, paff, c, "profile_country", country_raw=craw))
        else:
            p = with_aff_country(nm, paff)
            if craw:
                p["country_unparsed"] = craw
            out["students"].append(p)
    for nm, aff in listing("2015.laschool4education.com/faculty/"):
        prof = profiles.get(("faculty", fold(nm)))
        if prof:
            used.append(prof[2])
        out["faculty"].append(with_aff_country(nm, aff or (prof[0] if prof else None)))
    out["sources"] += sorted(set(used))
    h, u = page("2015", "2015.laschool4education.com/organizers/")
    out["sources"].append(u)
    sc = h[h.find("Steering Committee"):]
    sc = sc[:sc.find("</ul>")]
    for nm in re.findall(r"<li><a[^>]*>(.*?)</a></li>", sc, re.S):
        out["organizers"].append(person(clean(nm), role="Steering Committee"))
    nstud = len(out["students"])
    nc = sum(1 for s in out["students"] if s["country_basis"] == "profile_country")
    out["notes"] = [
        "Students: students-2015/ lists %d names although its text says 'we selected only 52 "
        "students from 392 excellent applications' (one selected student is not listed, or "
        "the text was not updated)." % nstud,
        "Country: %d of %d students have an archived profile page (student2015post/<slug>/ or "
        "?p=<id>) ending with a bare country line (e.g. Yana Fandakova, UC Davis -> Bulgaria), "
        "which looks like nationality/origin; others derive from affiliation if stated." % (nc, nstud),
        "Faculty: faculty/ list (%d). Profile pages also exist for Andrew N. Meltzoff and "
        "Patricia Kuhl, who are NOT on the faculty list page and are excluded." % len(out["faculty"]),
        "Organizers: organizers/ shows only the Steering Committee (no local staff names). "
        "The map icons on that page are not used for country.",
        "alumni/ ('Ancient Participants') is a merged 2011-2014 list without years; used only "
        "for cross-checks, not as a roster.",
    ]
    return out


def ed2016():
    out = {"students": [], "faculty": [], "organizers": [], "sources": [], "notes": []}
    def wp_people(url):
        h, u = page("2016", url)
        out["sources"].append(u)
        body = h[h.find('class="entry-content"'):]
        res = []
        # each person: <h4>Name</h4> <h6><small>Affiliation</small></h6> ... Keywords:
        txt = re.sub(r"(?s)<!--.*?-->", " ", body)
        for m in re.finditer(r"<h4[^>]*>(.*?)</h4>\s*<h6[^>]*>(.*?)</h6>", txt, re.S):
            if clean(m.group(1)):
                res.append((clean(m.group(1)), clean(m.group(2))))
        return res, h
    studs, h1 = wp_people("2016.laschool4education.com/?page_id=619")
    facs, h2 = wp_people("2016.laschool4education.com/?page_id=459")
    for nm, aff in studs:
        out["students"].append(with_aff_country(nm, aff))
    for nm, aff in facs:
        out["faculty"].append(with_aff_country(nm, aff))
    h, u = page("2016", "2016.laschool4education.com/?page_id=67")
    out["sources"].append(u)
    t = text_of(h[h.find('class="entry-content"'):])
    def grab(label, nxt):
        m = re.search(re.escape(label) + r"\s*(.*?)\s*" + re.escape(nxt), t)
        return m.group(1) if m else ""
    for role, seg in (("Local Organizers", grab("Local Organizers", "Local Team Members")),
                      ("Local Team Members", grab("Local Team Members", "Steering Committee")),
                      ("Steering Committee", grab("Steering Committee", "rganizing Institutions"))):
        seg = re.sub(r"\s+O$", "", seg)
        for nm in re.split(r"\s*(?:,|–| and )\s*", seg):
            nm = nm.strip(" .")
            if nm:
                out["organizers"].append(person(nm, role=role))
    out["notes"] = [
        "Students: ?page_id=619 (%d). Affiliation only; country derived from affiliation "
        "text where stated, else null." % len(out["students"]),
        "Faculty: ?page_id=459 (%d)." % len(out["faculty"]),
        "Organizers: ?page_id=67 (local organizers, local team, steering committee).",
        "The 2018 site's students-2/ and faculty/ pages are copies of these 2016 pages "
        "(WordPress migration, dated 2016-02) and are not 2018 data.",
    ]
    return out


def ed2018():
    out = {"students": [], "faculty": [], "organizers": [], "sources": [], "notes": []}
    def fusion(url):
        h, u = page("2018", url)
        out["sources"].append(u)
        res = []
        for m in re.finditer(r'<span class="fusion-button-text">(.*?)</span>.*?<div class="reading-box-description">(.*?)</div>', h, re.S):
            res.append((clean(m.group(1)), clean(m.group(2))))
        return res
    for nm, desc in fusion("2018.laschool4education.com/students-2018/"):
        alum = bool(re.search(r"\bALUMNI\b", desc))
        aff = re.sub(r"\s*\bALUMNI\b\s*", " ", desc).strip(" .") or None
        p = with_aff_country(nm, aff, alumni=True if alum else None)
        out["students"].append(p)
    for nm, desc in fusion("2018.laschool4education.com/faculty-2/"):
        out["faculty"].append(with_aff_country(nm, desc.strip(" .") or None))
    out["sources"].append("2018.laschool4education.com/organizers-2/")
    nal = sum(1 for s in out["students"] if s.get("alumni"))
    out["notes"] = [
        "Students: students-2018/ (%d; %d marked 'ALUMNI' = attended an earlier edition). "
        "Country derived from affiliation text (most entries end with a country)." % (len(out["students"]), nal),
        "Faculty: faculty-2/ ('Faculty Members', posted 2018-04-09) (%d). The 2018 site's "
        "faculty/ and students-2/ pages are 2016 copies and are ignored." % len(out["faculty"]),
        "Organizers: organizers-2/ lists only institutions (logos), no names.",
    ]
    return out


# --------------------------------------------------------------------------
# name matching across editions
# --------------------------------------------------------------------------
NICK = {"kathy": "kathryn", "mitch": "mitchell", "mitchel": "mitchell", "ken": "kenneth",
        "steve": "steven", "tom": "thomas", "hanna": "hannakatalin", "elisabeth": "elizabeth",
        "ghislane": "ghislaine", "pooja": "pooja"}
PARTICLES = {"de", "da", "do", "dos", "das", "del", "la", "las", "los", "van", "von", "y", "e", "dr"}


def name_tokens(n):
    f = fold(n)
    f = re.sub(r"\bmc\s+", "mc", f)
    f = re.sub(r"\([^)]*\)", " ", f)
    toks = [t for t in re.split(r"[^a-z]+", f) if t]
    toks = [t for t in toks if len(t) > 1 and t not in PARTICLES]
    if toks:
        toks[0] = NICK.get(toks[0], toks[0])
    return toks


def same_person(a, b):
    ta, tb = name_tokens(a), name_tokens(b)
    if len(ta) < 2 or len(tb) < 2:
        return ta == tb and bool(ta)
    if ta[0] != tb[0]:
        return False
    sa, sb = set(ta[1:]), set(tb[1:])
    return sa <= sb or sb <= sa


# Manual merges for cases the automatic rule cannot catch (evidence in notes).
ALIASES = {"Andreas": "Andreas Obersteiner"}


def cluster(names):
    """Union-find clustering of name strings -> {name: canonical}"""
    names = sorted(set(names) | {ALIASES[n] for n in names if n in ALIASES},
                   key=lambda s: (-len(name_tokens(s)), fold(s)))
    parent = {n: n for n in names}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if same_person(a, b):
                union(a, b)
    for a, b in ALIASES.items():
        if a in parent:
            union(b, a)
    return {n: find(n) for n in names}


def crosscheck_2015_alumni(eds):
    """Compare our 2011-2014 rosters with the 2015 'Ancient Participants' page."""
    import difflib
    h, u = page("2015", "2015.laschool4education.com/alumni/")
    if not h:
        return None
    i = h.find("<h2>Alumni:</h2>")
    grab = lambda part: list(OrderedDict.fromkeys(
        clean(n) for n in re.findall(r'<li class="alumni-encima">(.*?)</li>', part, re.S)))
    fac, alu = grab(h[:i]), grab(h[i:])
    ros = [p["name"] for y in ("2011", "2012", "2013", "2014") if y in eds for p in eds[y]["students"]]
    rfac = [p["name"] for y in ("2011", "2012", "2013", "2014") if y in eds for p in eds[y]["faculty"]]
    def best(n, pool):
        m = difflib.get_close_matches(fold(n), [fold(x) for x in pool], n=1, cutoff=0.6)
        return next((x for x in pool if fold(x) == m[0]), None) if m else None
    def unmatched(src, pool):
        return [OrderedDict(name=n, closest=best(n, pool)) for n in src
                if not any(same_person(n, x) for x in pool)]
    return OrderedDict(
        page=u,
        alumni_entries=len(alu), ancient_faculty_entries=len(fac),
        alumni_not_matched_in_2011_2014_student_rosters=unmatched(alu, ros),
        roster_students_2011_2014_not_on_page=unmatched(list(OrderedDict.fromkeys(ros)), alu),
        ancient_faculty_not_matched_in_2011_2014_faculty=unmatched(fac, rfac),
        note=("The page is a merged 2011-2014 list without years (some people appear twice "
              "under name variants). Its per-person country tooltips are not used: some are "
              "inconsistent with the edition rosters."),
    )


# --------------------------------------------------------------------------
def flat_countries(c):
    if c is None:
        return []
    return c if isinstance(c, list) else [c]


SITE_CLAIMS = [
    ("2011", "2011.laschool4education.com/?page=students",
     "students from fifty-two different countries who attended the LA School in San Pedro de Atacama"),
    ("2011", "2011.laschool4education.com/?page=home",
     "Thirty five faculty presented their latest research to students"),
    ("2014", "2014.laschool4education.com/",
     "In previous editions more than 100 researchers have experienced the School"),
    ("2014", "2014.laschool4education.com/",
     "the LASchool provides full scholarships for 50 students and over 40 researchers"),
    ("2015", "2015.laschool4education.com/",
     "All these experiences have brought together more than 150 researchers and 200 students"),
    ("2015", "2015.laschool4education.com/students-2015/",
     "we selected only 52 students from 392 excellent applications from different countries"),
    ("2016", "2016.laschool4education.com/?page_id=86",
     "All these experiences have brought together more than 150 researchers and 250 students"),
    ("2018", "2018.laschool4education.com/",
     "All these experiences have brought together more than 240 researchers and 350 students"),
]


def main():
    eds = OrderedDict()
    for ed, fn in (("2011", ed2011), ("2012", ed2012), ("2013", ed2013), ("2014", ed2014),
                   ("2015", ed2015), ("2016", ed2016), ("2018", ed2018)):
        if not manifest(ed):
            continue
        r = fn()
        for role in ("students", "faculty", "organizers"):
            before = len(r[role])
            r[role] = [p for p in r[role] if p["name"]]
            if len(r[role]) != before:
                r["notes"].append("%d empty-name %s entr%s on the page dropped." % (
                    before - len(r[role]), role, "y" if before - len(r[role]) == 1 else "ies"))
        r["notes"] = " ".join(r["notes"])
        eds[ed] = r
    if manifest("root-2010"):
        eds["2010"] = {"students": [], "faculty": [], "organizers": [], "sources": [],
                       "notes": "root-2010 present but not parsed (no roster pages identified)."}

    # verify the claims are literally on the pages we cite
    claims = []
    for ed, url, quote in SITE_CLAIMS:
        h, _ = page(ed, url)
        ok = bool(h) and re.sub(r"\s+", " ", quote) in text_of(h)
        claims.append(OrderedDict(edition=ed, page=url, quote=quote, verified_in_local_copy=ok))

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "rosters.json"), "w", encoding="utf-8") as fh:
        json.dump(eds, fh, ensure_ascii=False, indent=1)

    # ---- stats
    all_students = [s["name"] for e in eds.values() for s in e["students"]]
    all_faculty = [s["name"] for e in eds.values() for s in e["faculty"]]
    all_org = [s["name"] for e in eds.values() for s in e["organizers"]]
    cl = cluster(all_students + all_faculty + all_org)
    merges = defaultdict(set)
    for n, c in cl.items():
        merges[c].add(n)
    merged = {c: sorted(v) for c, v in merges.items() if len(v) > 1}

    stats = OrderedDict(editions=OrderedDict())
    stud_years = defaultdict(set)
    fac_years = defaultdict(set)
    all_c, all_c_strict = set(), set()
    for ed, e in eds.items():
        st = e["students"]
        cs, cs_strict, bases = set(), set(), defaultdict(int)
        with_c = 0
        for s in st:
            stud_years[cl[s["name"]]].add(ed)
            fc = flat_countries(s["country"])
            if fc:
                with_c += 1
                bases[s["country_basis"]] += 1
                cs.update(fc)
                io = set(s.get("country_from_institution_table") or [])
                cs_strict.update(c for c in fc if c not in io)
        for f in e["faculty"]:
            fac_years[cl[f["name"]]].add(ed)
        fac_c = set()
        for f in e["faculty"]:
            fac_c.update(flat_countries(f["country"]))
        all_c |= cs
        all_c_strict |= cs_strict
        stats["editions"][ed] = OrderedDict(
            students=len(st),
            students_returning_alumni_flagged=sum(1 for s in st if s.get("alumni") or s.get("role")),
            faculty=len(e["faculty"]),
            organizers=len(e["organizers"]),
            students_with_country=with_c,
            student_country_basis=dict(bases),
            student_countries_count=len(cs),
            student_countries=sorted(cs),
            student_countries_strict_count=len(cs_strict),
            student_countries_strict=sorted(cs_strict),
            faculty_with_country=sum(1 for f in e["faculty"] if f["country"]),
            faculty_countries_known=sorted(fac_c),
        )
    people = set(cl.values())
    students_u = set(stud_years)
    faculty_u = set(fac_years)
    stats["overall"] = OrderedDict(
        editions_parsed=list(eds.keys()),
        student_entries=len(all_students),
        unique_students=len(students_u),
        students_attending_multiple_editions=sorted(
            [OrderedDict(name=n, editions=sorted(y)) for n, y in stud_years.items() if len(y) > 1],
            key=lambda d: (-len(d["editions"]), fold(d["name"]))),
        faculty_entries=len(all_faculty),
        unique_faculty=len(faculty_u),
        unique_people_students_faculty_organizers=len(people),
        people_both_student_and_faculty=sorted(students_u & faculty_u, key=fold),
        unique_student_countries=len(all_c),
        student_countries=sorted(all_c),
        unique_student_countries_strict=len(all_c_strict),
        student_countries_strict=sorted(all_c_strict),
        name_merges=merged,
        method=("Names matched across editions by accent/case-insensitive comparison: same "
                "first name (with a small nickname map, e.g. Kathy=Kathryn, Mitch=Mitchell, "
                "Hanna=Hannakatalin) and one surname-token set contained in the other. "
                "'strict' country sets exclude countries inferred only from the curated "
                "institution table (country_basis='affiliation_institution')."),
    )
    # cumulative totals (to compare with the sites' own "more than N" statements)
    cum = OrderedDict()
    se, fe, sn, fn_ = 0, 0, [], []
    for ed, e in eds.items():
        se += len(e["students"]); fe += len(e["faculty"])
        sn += [p["name"] for p in e["students"]]; fn_ += [p["name"] for p in e["faculty"]]
        cum["2011-" + ed] = OrderedDict(
            student_entries=se, unique_students=len(set(cluster(sn).values())),
            faculty_entries=fe, unique_faculty=len(set(cluster(fn_).values())))
    stats["cumulative"] = cum
    nat_like, inst_like = set(), set()
    for e in eds.values():
        for p in e["students"]:
            tgt = nat_like if p["country_basis"] in ("nationality", "profile_country") else inst_like
            tgt.update(flat_countries(p["country"]))
    stats["overall"]["student_countries_nationality_basis"] = sorted(nat_like)
    stats["overall"]["student_countries_institution_basis"] = sorted(inst_like)
    stats["cross_check_2015_ancient_participants"] = crosscheck_2015_alumni(eds)
    stats["site_claims"] = claims
    with open(os.path.join(OUT, "stats.json"), "w", encoding="utf-8") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1)
    for ed, s in stats["editions"].items():
        print(ed, "students=%d faculty=%d org=%d with_country=%d countries=%d strict=%d" % (
            s["students"], s["faculty"], s["organizers"], s["students_with_country"],
            s["student_countries_count"], s["student_countries_strict_count"]))
    o = stats["overall"]
    print("unique students", o["unique_students"], "unique faculty", o["unique_faculty"],
          "unique people", o["unique_people_students_faculty_organizers"],
          "countries", o["unique_student_countries"], "strict", o["unique_student_countries_strict"])
    for c in claims:
        if not c["verified_in_local_copy"]:
            print("CLAIM NOT VERIFIED:", c, file=sys.stderr)


if __name__ == "__main__":
    main()
