# LOTR TCG card data (lotrtcg-card-data)

Every card of the Lord of the Rings Trading Card Game as JSON, built from the [Players Council wiki](https://wiki.lotrtcgpc.net) and [Gemp](https://github.com/PlayersCouncil/gemp-lotr). Used by Red Book (the PC deck site) and anything else that needs card data.

**Nobody edits `data/` by hand.** It's rebuilt from its sources:

| Source | Provides |
|---|---|
| The wiki (Cargo tables `Cards`, `CardReleases`, `CardSets`) | The cards: their IDs, facts, game text, lore, every revision with issuer and release date, every language |
| Gemp (`config.json` → `gemp.branch`) | Which blueprint IDs exist, and the alternate-ID mapping (`blueprintMapping.txt`) |
| The CDN file list (`files.lotrtcgpc.net/_dirindex/manifest.json`) | Where each image the wiki names is in the CDN's image tree (`config.json` → `cdn.tree`), if it's there at all |
| `timeline/format-timeline.json` (committed; written by decipher-map's `ru_formats.py`) | The format timeline: the official formats, their micro-formats, what changed at the start of each (errata, lists, cards legal on their own), and each one's nearest Gemp hall format |

To fix a card, fix the wiki (or Gemp); the next build picks it up. `data/report.md` lists where the sources disagree.

## Data

| File | Contents |
|---|---|
| `data/cards/*.json` | One file per Gemp set: `01.json` for Decipher sets (and `30.json` to `33.json` for the Hobbit Draft Game), `V01.json` for V-set 1 (Gemp set 101). `sets.json` gives each set's file. Schema: `schema/card-set.schema.json` |
| `data/sets.json` | Set names, wiki set IDs, release dates, data file and `kind` (`decipher`, `fan` for the Hobbit Draft Game, `pc` for V-sets) |
| `data/errata-batches.json` | Errata batches (issuer + release date), with names from `errata-batches.json` where given |
| `data/version.json` | What the data was built from (wiki revision, Gemp commits, CDN manifest hash), a content hash, counts |
| `data/report.json`, `data/report.md` | Where the wiki, Gemp and the CDN disagree |
| `data/format-timeline.json` | The format timeline, copied from `timeline/` by the build after checking every card and revision it names against this build (problems are in the report's timeline section). Its schema: decipher-map's `notes/format-timeline-data.md`, Layer 6 |

A card record is a wiki card:

```json
{
 "id": "LOTR-EN01S040",
 "gemp_id": "1_40",
 "set": "1", "number": 40,
 "wiki": "https://wiki.lotrtcgpc.net/wiki/Elrond,_Lord_of_Rivendell_(1R40)",
 "collInfo": "1R40", "title": "Elrond", "subtitle": "Lord of Rivendell", "gameText": "…",
 "images": {"1x": "https://cdn.lotrtcgpc.net/wiki/1X/EN/01/LOTR-EN01S040.0_card.jpg", "2x": "…", "4x": "…", "foil": "…", "portrait": "…"},
 "revs": [
  {"revision": 1, "issuer": "PC", "releaseDate": "2021-03-20", "batch": "pc-2021-03-20", "gemp_id": "51_40",
   "fields": {"gameText": "…"},
   "images": {"1x": "https://cdn.lotrtcgpc.net/wiki/1X/EN/01/LOTR-EN01S040.1_card.jpg", "2x": "…", "4x": "…"}}
 ],
 "lang": {
  "DE": {"S": {"fields": {"subtitle": "Herrscher von Bruchtal", "lore": "…"}, "images": {"1x": "…"}}, "F": {}}
 }
}
```

- `id` is the card's wiki ID without its revision. A revision's own wiki ID is `id`, a dot and its `revision`: `LOTR-EN01S040.1`.
- `gemp_id` is the Gemp blueprint the card is played under; `set` and `number` are that blueprint's.
- **A field is there only when it has a value.** There are no nulls and no empty lists: a card with no signet has no `signet`, one with no later revision has no `revs`.
- **The record's own fields are the card as first printed** (revision 0), and its `images` are that printing's.
- `revs` lists the later revisions in order. A revision's `fields` are only what it changes; anything not listed stays as the revision before left it.
  - `issuer` is `Decipher`, `PC` (the Player's Council) or `Gemp`. `Gemp` marks a correction Gemp plays the card with that is neither Decipher's errata nor a PC erratum (a clause the printed card left out, for instance); it has no `batch`.
  - A revision that changes the card type carries `type`; allies and sites carry `homeSites` (`["2T", "8T"]`).
  - A revision that **removes** a printed value gives it explicitly as "none": `"0"` for a stat modifier (`strengthMod: "0"`), `"None"` for `signet`, `block` or `arrowDirection`.
  - A revision carries its own `images`, with a `portrait` only where it differs from the card's.
- **Which revision is "the card" depends on who is asking**, so the data doesn't pick one. What Gemp does:
  - Under the card's `gemp_id`, Gemp plays the card with Decipher's and Gemp's revisions applied. For a Decipher set that leaves the PC's revisions out. Any other set (the V-sets, the Hobbit Draft Game) has no errata blueprints, so there the PC's revisions apply too.
  - A PC erratum of a Decipher card is a blueprint of its own in Gemp (`51_40`, set + 50). That blueprint is the `gemp_id` of the revision it plays: the card with every revision up to that one applied.
- Companions with no printed resistance have resistance 6 (how they're ruled in post-Shadows play); the wiki stores that 6.
- `lang` holds printings in other languages: by language code, then by the subset letter in the printing's own wiki ID (`S` standard, `F` foil), so `lang.DE.F` is `LOTR-DE01F040.0`. A printing has `fields` (only what differs from English) and `images` where the wiki has them; `{}` is a printing known to exist and nothing more.
- `reprints` are the Gemp IDs mapped to this card (promos, alternate images, reprints); `alts` are the wiki's other English printings of it, each with its own `id`, `gemp_id`, `wiki` page and `images`.
- `images` are image URLs on `cdn.lotrtcgpc.net`: `1x` (standard size), `2x` and `4x` (larger renders), `foil` (a scan of the foil printing) and `portrait`. Each is there only if the file is in the CDN's image tree (`wiki/1X/`, `wiki/2X/`, `wiki/4X/`), found by the file name the wiki gives; with none, `images` is left out.
  - `foil` is found by file name: a foil scan has the clean image's name with only the subset letter changed (`S` to `F`, `O` to `G`; `config.json` → `cdn.tree.foilOf`). Where the wiki's row names the scan itself, as for Masterworks, `1x` is the clean image and the scan is `foil`.
- `wiki` is the card's page on the wiki, taken from where the wiki stores the card's data (`Data:<page>/Data`), so it is the wiki's own page name.
- A Gemp blueprint with no wiki card has no record: the report lists it.

Pin a commit or tag rather than reading `main` if a consumer needs stable data.

## Building

The scheduled workflow (`.github/workflows/build.yml`) runs daily:

1. **Check** (three small requests): the wiki's newest revision in the Data, Template and Module namespaces, Gemp's latest commits on the card paths, and the CDN manifest's hash. If they match `data/version.json`, it stops there.
2. **Build** only when something changed: a sparse checkout of Gemp's card files and blueprint mapping, the wiki pull (paced at one request every 2 seconds, since the wiki rate-limits; cached by wiki revision and by the fields the build asks for), then the data and the report.
3. **Commit** `data/` if the output changed.

Run it from the Actions tab (with "force" to rebuild regardless).

Locally:

```bash
pip install -r requirements-dev.txt
python -m cardbuild check
python -m cardbuild build --gemp /path/to/gemp-lotr --wiki-cache .cache/wiki
python -m pytest
```

`--gemp-sha` skips the GitHub API lookups when they aren't reachable; `--manifest` uses a saved CDN manifest.

## The format timeline

`timeline/format-timeline.json` is the one input committed by hand: decipher-map builds it from the Decipher archive,
the rules documents and this card data, and it is copied in when it changes. It names cards by their `id` here. The
build copies it to `data/format-timeline.json` unchanged, and lists in the report any card it names that the build
doesn't have, or any revision a card doesn't have. A timeline of a schema the build doesn't read
(`cardbuild/timeline.py` → `SCHEMA`) is reported and not copied. Its hash is one of the sources in `data/version.json`, so committing a new timeline makes
the next scheduled check rebuild. Remove the file and the build removes the copy.

## Exceptions

`overrides.json` holds one-off Gemp ID fixes the wiki can't express. Each rule must match exactly one English wiki card or the build fails, so a rule never silently stops applying. Today there's one: Soldier's Cache, which the wiki records as 18_59 and Gemp keeps as 17_35.

`overrides.json` → `titles` lists wiki cards that are a printing of a Gemp card under another title, which the build would otherwise take for a wrong Gemp ID and leave out. Today there's one: `0_85`, the French promo of Beastly Olog-hai, which Gemp maps to `11_108`. Each rule is `{wiki, gempId, note}` and must name a wiki card carrying that Gemp ID, or the build fails.

`overrides.json` → `acknowledged` lists known differences between the wiki and Gemp that aren't errors (Gemp's own version labels, for instance). Each is `{gempId, field, note}`; the report moves matching entries to its "acknowledged" section instead of listing them as mismatches.

## The report

`data/report.md` compares every value the wiki and Gemp both describe: title, subtitle, uniqueness, card type, culture, side, twilight or shadow number, strength, vitality and resistance, ring-bearer, signet, site number and home sites, block, arrow direction, and the printed bonuses on possessions, artifacts, conditions and followers. It also lists Gemp keywords, races, item classes and event phases the wiki shows nowhere, game text whose numbers differ, wiki game text with paragraphs run together or markup left in it, the English cards, versions and alternate printings with no image in the tree, and wiki cards whose data isn't stored on `Data:<card page>/Data`. The comparison is of the card as Gemp plays it under each blueprint ID, revisions applied, so a PC erratum's values are compared with Gemp's errata blueprint; a difference there means the wiki's revision doesn't record what the erratum changed.
