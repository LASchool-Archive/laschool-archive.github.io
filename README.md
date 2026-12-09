# LASchool archive

Recovered websites of the **Latin American School for Education, Cognitive and Neural Sciences**
(LASchool), 2011–2018, rebuilt from the [Internet Archive's Wayback Machine](https://web.archive.org/web/*/laschool4education.com*)
after the original sites at `*.laschool4education.com` went offline.

Live at **https://laschool-archive.github.io/**

| Edition | Place | Original address |
| --- | --- | --- |
| 2011 | San Pedro de Atacama, Chile | 2011.laschool4education.com |
| 2012 | El Calafate, Patagonia, Argentina | 2012.laschool4education.com |
| 2013 | Itacaré, Bahia, Brazil | 2013.laschool4education.com |
| 2014 | Punta del Este, Uruguay | 2014.laschool4education.com |
| 2015 | San Pedro de Atacama, Chile | 2015.laschool4education.com |
| 2016 | Near Buenos Aires, Argentina | 2016.laschool4education.com |
| 2018 | Termas El Corazón, Chile | 2018.laschool4education.com |

The main domain `laschool4education.com` was later parked and then reused by an unrelated site,
so only captures from before that are used (2009–2019).

## Contributing photos and documents

Many photos and attachments were never captured by the Wayback Machine. If you have photos,
programs, posters or project reports from any school, see [CONTRIBUTING.md](CONTRIBUTING.md):
upload photos to `contributions/<year>/` from the GitHub website (no setup needed), or open an issue.

## How it was built

```sh
./scripts/fetch_all.sh            # download every capture into raw/<edition>/ (slow: archive.org rate limits)
python3 scripts/build_site.py --fetch-missing   # rewrite links into docs/<edition>/, recover referenced files
python3 scripts/supplement_2012.py               # add early-2012 main-domain pages to the 2012 edition
python3 scripts/extract_rosters.py && python3 scripts/make_hub_stats.py   # students and faculty -> data/
python3 scripts/build_hub.py      # landing page, people page and photo galleries
```

- `scripts/fetch_wayback.py` takes the newest good capture of every URL, skipping parking and spam pages.
- `scripts/build_site.py` rewrites links so each site works on its own, including links between editions.
  Links to pages that were never captured go to the Wayback Machine.
- `raw/<edition>/manifest.json` records which capture (timestamp and original URL) each file came from.

The content belongs to the LASchool organizers, faculty and participants. This repository only preserves it.
