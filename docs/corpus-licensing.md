# Corpus licensing triage

Every film that enters the detonation-detection corpus gets a `license_bucket`
in `data/corpus/films_harvested.jsonl` (assigned by `scripts/ia_harvest.mjs`).
Only buckets **(a)–(c)** advance past Phase 1. Bucket **(d)** is excluded from
v1 and listed in the appendix below with its reason.

## The buckets

### (a) `us-gov-pd` — U.S. Government work, public domain
Works produced by federal employees/agencies (DOE, AEC, FCDA, DoD, military
services, national labs operating for DOE/NNSA) are not eligible for copyright
(17 U.S.C. §105). LLNL operates for DOE/NNSA and released these films publicly
in 2017.

*Worked example:* `gov.doe.0800014` "Nuclear Test Film - Damage and
Destruction" — creator "Department of Energy", `gov.doe.*` identifier, explicit
CC0 public-domain dedication on the IA item. → `us-gov-pd`.

### (b) `license-ok` — explicit compatible license
Items with an explicit `licenseurl` that is PD Mark, CC0, CC-BY, or
CC "publicdomain" dedication.

*Worked example:* `OperatonTeapotRestoredColours` "Military effects studies on
Operation Teapot (restored colours)" — CC0 dedication on a community restoration
of a USAF Lookout Mountain film. → `license-ok`. (Non-compatible licenses such
as CC BY-NC / CC BY-NC-SA do **not** qualify — see appendix.)

### (c) `mirror-of-us-gov` — third-party mirror of (a)
Mirroring does not change rights: a copy of a U.S. Government work stays public
domain. This covers the `llnlnucleartests` collection (YouTube mirrors of
LLNL's 2017 release, `youtube-*` identifiers) and folkscanomy/NARA copies.

*Worked example:* `youtube-PFmyORjeUbc` "Operation Teapot - Tesla 28601" —
YouTube mirror of the LLNL release, creator "Lawrence Livermore National
Laboratory", in `collection:llnlnucleartests`. → `mirror-of-us-gov`.

### (d) `review-exclude` — excluded from v1
Commercial licensors, asserted non-PD terms, or unclear provenance. These are
kept in `candidates.jsonl` for the record but never enter the dataset.

*Worked example:* `AFP-67AG_NET356_R-6` "Hiroshima Bombing and Crossroads
Nuclear Weapons Test" — in the `35mmstockfootage` collection (commercial stock
footage licensor), no creator, no licenseurl. → `review-exclude`.

## Assumption (explicit, per plan)
Contractor-produced films for the U.S. Government (e.g. Lookout Mountain
Laboratory productions for the USAF/AEC) are treated as U.S. Government works
under §105's "prepared for the Government" practice as reflected by DOE/DoD's
own declassification-and-release program and the publicdomain marks NARA
applies to these records. Any item where that assumption feels shaky goes to
bucket (d) instead.

## Appendix — excluded / flagged items observed in the v1 crawl

| Identifier | Reason |
|---|---|
| `collection:PeriscopeFilm AND (atomic OR nuclear)` (query) | PeriscopeFilm is a commercial licensor — entire query result set auto-flagged `review-exclude`. The relay used for the 2026-07-20 crawl could not retrieve this page; rerun `node scripts/ia_corpus_search.mjs --tier T3` to repopulate before Phase 2. |
| `AFP-67AG_NET356_R-6` | `35mmstockfootage` collection (commercial stock licensor), no license. |
| `aapb-cpb-aacip-15-ft8df6k85x` | WGBH "The Weapon of Choice" — CC BY-NC 4.0 (non-commercial-only; not PD-compatible). |
| `BikiniRadioBiologicalLaboratory_201509` | uwlibraries copy asserted CC BY-NC-SA 3.0. (The AEC original `BikiniRadiobiologicalLaboratory` is PD Mark and included.) |
| `hiroshima-mon-amour-1959` | Feature film (Resnais), under copyright; matched the keyword search only. |
| `the-iron-curtain-1948_202505` | Feature film (drama), not a test film. |
| `Them.theatrical` | Feature film (1954 monster movie), no license. |
| `atom-bomb`, `hiroshima-aftermath-usaf-film-1946`, `tensecondsthatshooktheworld`, `taleoftwocitieshiroshimanagasaki` | Provenance unclear from search metadata alone; held for human triage (`needs_triage`). May be promoted to (a)/(c) after metadata review. |
| `youtube-2tfh6OUUYUw` | LLNL PR video ("The Martian" author visit), not a test film — matched the LLNL creator query; exclude on content grounds. |
| talkingsticktv `youtube-*` ("Declassified U.S. Nuclear Test Film #NN", 17 items) | Third-party YouTube mirrors consistent with LLNL's 2017 public release numbering → bucket (c), but flagged `needs_triage` until titles are cross-checked against the LLNL originals during harvest. |

Note: `data/corpus/candidates.jsonl` records canonical IA collections only;
`fav-*` personal-favorite pseudo-collections returned by the search API are
stripped as noise. The full raw metadata cache in `.cache/ia_meta/` (gitignored)
is rebuilt on demand by `scripts/ia_harvest.mjs`.
