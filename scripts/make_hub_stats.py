#!/usr/bin/env python3
"""Summarize data/rosters.json into data/hub_stats.json for the landing and people pages."""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_rosters import cluster, flat_countries  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

# Where each year's student countries come from (see the notes in rosters.json).
NOTES = {
    "2011": "Nationality, as listed on the site",
    "2012": "Names from the Journal Club groups; no countries recorded",
    "2013": "Country of each student's institution",
    "2014": "Includes 9 returning students; country as listed",
    "2015": "Country as listed on each profile",
    "2016": "Country of each student's institution",
    "2018": "Country of each student's institution",
}


def main():
    rosters = json.load(open(os.path.join(DATA, "rosters.json")))
    years = {}
    for y, r in rosters.items():
        countries = {c for p in r["students"] for c in flat_countries(p.get("country"))}
        years[y] = {"students": len(r["students"]), "faculty": len(r["faculty"]),
                    "student_countries": len(countries) or None, "note": NOTES.get(y, "")}

    def unique(role):
        names = [p["name"] for r in rosters.values() for p in r[role]]
        return cluster(names), names

    smap, snames = unique("students")
    fmap, _ = unique("faculty")
    # A student counts once per country, however many schools they attended.
    person_countries = {}
    for r in rosters.values():
        for p in r["students"]:
            person_countries.setdefault(smap[p["name"]], set()).update(flat_countries(p.get("country")))
    counts = Counter(c for cs in person_countries.values() for c in cs)
    n_students = len(set(smap.values()))
    n_faculty = len(set(fmap.values()))
    repeat = sum(1 for k in set(smap.values()) if sum(1 for n in snames if smap[n] == k) > 1)

    out = {
        "unique_students": n_students,
        "unique_faculty": n_faculty,
        "countries_total": len(counts),
        "summary": (f"{n_students} students and {n_faculty} faculty took part across the seven schools. "
                    f"{repeat} students came to more than one school."),
        "caption": ("Counts come from the student and faculty lists on each website. Most years record the country "
                    "of the student's institution rather than nationality, so country counts are approximate."),
        "countries_caption": f"Number of students per country, counting each person once ({len(counts)} countries).",
        "years": years,
        "countries": sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])),
    }
    json.dump(out, open(os.path.join(DATA, "hub_stats.json"), "w"), indent=1, ensure_ascii=False)
    print(out["summary"], f"{len(counts)} countries")


if __name__ == "__main__":
    main()
