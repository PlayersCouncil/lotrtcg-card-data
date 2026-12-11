# LOTR TCG card data (lotrtcg-card-data)

Every card of the Lord of the Rings Trading Card Game as JSON, built from the [Players Council wiki](https://wiki.lotrtcgpc.net) and [Gemp](https://github.com/PlayersCouncil/gemp-lotr). Used by Red Book (the PC deck site) and anything else that needs card data.

**Nobody edits `data/` by hand.** It's rebuilt from its sources (but for `data/format-timeline.json`, which decipher-map writes: see "The format timeline"):

| Source | Provides |
|---|---|
| The wiki (Cargo tables `Cards`, `CardReleases`, `CardSets`) | The cards: their IDs, sets and numbers, facts, game text, lore, every revision with issuer and release date, every language, and which card is a printing of which (`ReprintBaseID`) |
| Gemp (`config.json` → `gemp.branch`) | Which blueprint IDs exist, and which are copies of which (`blueprintMapping.txt`): the `gemp_id` of the cards and revisions Gemp has |
| The CDN file list (`files.lotrtcgpc.net/_dirindex/manifest.json`) | Where each image the wiki names is in the CDN's image tree (`config.json` → `cdn.tree`), if it's there at all |
| `data/format-timeline.json` (committed; written by decipher-map's `ru_formats.py`) | The format timeline: the official formats, their micro-formats, what changed at the start of each (errata, lists, cards legal on their own), and each one's nearest Gemp hall format. Published as it is; the build checks it against the cards |

To fix a card, fix the wiki (or Gemp); the next build picks it up. `data/report.md` lists where the sources disagree.

## Data

| File | Contents |
|---|---|
| `data/cards/*.json` | One file per wiki set: `01.json` for set 1 (`00.json` for the promotional set, `30.json` to `33.json` for the Hobbit Draft Game), `V01.json` for set V1. `sets.json` gives each set's file. Schema: `schema/card-set.schema.json` |
| `data/locations.json` | Where the wiki's pages and the card images are: the two addresses every `wiki` and `images` path in the card files follows |
| `data/sets.json` | The sets by their wiki ID (`set`: `1`, `V1`), each with its number in Gemp (`gemp_set`: `1`, `101`), name, release date, data file and `kind` (`decipher`, `fan` for the Hobbit Draft Game, `pc` for V-sets) |
| `data/errata-batches.json` | Errata batches (issuer + release date), with names from `errata-batches.json` where given |
| `data/version.json` | What the data was built from (wiki revision, Gemp commits, CDN manifest hash), a content hash, counts |
| `data/report.json`, `data/report.md` | Where the wiki, Gemp and the CDN disagree |
| `data/format-timeline.json` | The format timeline, as decipher-map wrote it. The build checks every card and revision it names against this build (problems are in the report's timeline section). Its schema: decipher-map's `notes/format-timeline-data.md`, Layer 6 |

A card record is a wiki card, whether or not Gemp has it:

```json
{
 "id": "LOTR-EN01S040",
 "gemp_id": "1_40",
 "set": "1", "number": 40,
 "wiki": "/Elrond,_Lord_of_Rivendell_(1R40)",
 "aka": ["…"],
 "collInfo": "1R40", "rarity": "R",
 "revs": [
  {"revision": 0,
   "fields": {"culture": "Elven", "side": "Free Peoples", "type": "Ally", "title": "Elrond", "subtitle": "Lord of Rivendell",
              "unique": 1, "subtypes": "Elf", "twilight": 4, "strength": 8, "vitality": 4, "siteNumber": 3, "gameText": "…", "lore": "…"},
   "images": {"1x": "/1X/EN/01/LOTR-EN01S040.0_card.jpg", "2x": "/2X/EN/01/LOTR-EN01S040.0_card.jpg", "4x": "…", "foil": "…", "portrait": "…"}},
  {"revision": 1, "issuer": "PC", "releaseDate": "2021-03-20", "batch": "pc-2021-03-20", "gemp_id": "51_40",
   "fields": {"gameText": "…"},
   "images": {"1x": "/1X/EN/01/LOTR-EN01S040.1_card.jpg", "2x": "…", "4x": "…"}}
 ],
 "lang": {
  "DE": {"fields": {"subtitle": "Herrscher von Bruchtal", "lore": "…"}, "images": {"1x": "…"}},
  "PL": {}
 }
}
```

- **`wiki` and every `images` value are paths, starting with a slash.** `data/locations.json` has the address each follows:

  ```json
  {
   "wiki": "https://wiki.lotrtcgpc.net/wiki",
   "images": "https://cdn.lotrtcgpc.net/wiki"
  }
  ```

  A card's page is `locations.wiki` + its `wiki` (`https://wiki.lotrtcgpc.net/wiki/Elrond,_Lord_of_Rivendell_(1R40)`), and an image is `locations.images` + its path (`https://cdn.lotrtcgpc.net/wiki/1X/EN/01/LOTR-EN01S040.0_card.jpg`).
- `id` is the card's wiki ID without its revision. A revision's own wiki ID is `id`, a dot and its `revision`: `LOTR-EN01S040.1`.
- `gemp_id` is the card's Gemp ID, as the wiki names it. A card Gemp doesn't have has none.
- `set` and `number` are the wiki's: the set's wiki ID (`1`, `V1`; `sets.json` gives each set's number in Gemp) and the card's number among the cards of its subset. In a set's file the standard cards come first, then each other subset (alternate images, masterworks and so on), by number.
- **A field is there only when it has a value.** A card with no signet has no `signet`, one with no reprints has no `reprints`, and there are no empty lists.
- **`null` is a statement, never a placeholder.** It is written only in `fields`, and in two places: on a later revision, where the revision removes a value the card had, and on a reprint's revision 0, where the original has a value and that printing has none (see "Reprints").
- `aka` lists nicknames players call the card by. They come from `aka.json` (by card `id`), kept by hand.
- **The card itself is in `revs`**, revision by revision in order.
  - Revision 0 is the card as first printed, with every field it has, and that printing's `images`. Every record has it, first.
  - A later revision's `fields` are only what it changes; anything not listed stays as the revision before left it.
  - `issuer` (on a later revision) is `Decipher`, `PC` (the Player's Council), `Gemp` or `Enola` (the maker of the Hobbit Draft Game, on that game's cards). `Gemp` marks a correction Gemp plays the card with that is neither Decipher's errata nor a PC erratum (a clause the printed card left out, for instance); it has no `batch`.
  - A revision that changes the card type carries `type`; allies and sites carry `homeSites` (`["2T", "8T"]`).
  - A revision that **removes** a printed value gives it as `null` (`"signet": null`, `"subtypes": null`, `"strengthMod": null`). From that revision on the card has no such value. The wiki writes these as words (`None`; `0` for a stat modifier): the build reads each as the null it stands for, so none of them is in the data as a string.
  - A later revision carries its own `images`, with a `portrait` only where it differs from revision 0's.
- `unique` is how many copies of the card a player may have in play: `1` for a unique card (one dot before its title), `2` or `3` for a two- or three-dot card, `4` for a card with no dot.
  - The wiki records only unique or not, so the dots of a two- or three-dot card are Gemp's; the report lists each one taken from there. A number of dots on the wiki itself stands over Gemp's.
- **Which revision is "the card" depends on who is asking**, so the data doesn't pick one. What Gemp does:
  - Under the card's `gemp_id`, Gemp plays the card with Decipher's and Gemp's revisions applied. For a Decipher set that leaves the PC's revisions out. Any other set (the V-sets, the Hobbit Draft Game) has no errata blueprints, so there every revision applies, whoever issued it.
  - A PC erratum of a Decipher card is a blueprint of its own in Gemp (`51_40`, set + 50). That blueprint is the `gemp_id` of the revision it plays: the card with every revision up to that one applied.
- Companions with no printed resistance have resistance 6 (how they're ruled in post-Shadows play); the wiki stores that 6.
- `lang` holds the card in other languages, by language code: `fields` (only what differs from English) and `images`, each where the wiki has it. `{}` is a language the card is known to be printed in and nothing more. A language's printings (standard, foil) are one entry.
- `gameText` is one line of plain text, with culture symbols as `[GONDOR]` and twilight as `(2)`. English text is the wiki's `GameText`, with stray spaces and the symbols' spelling tidied; other languages' is its `TaggedGameText` without the markup. The report lists the English cards where those two wiki fields say different things.
- `reprints` are the `id`s of the card's reprints, each a record of its own; `alts` are its printings that were never physical. See "Reprints".
- `images` are the image files, as paths in the CDN's image tree: `1x` (standard size), `2x` and `4x` (larger renders), `foil` (a scan of the foil printing) and `portrait`. Each is there only if the file is in the tree (its `1X/`, `2X/` and `4X/` folders), found by the file name the wiki gives; with none, `images` is left out.
  - `foil` is found by file name: a foil scan has the clean image's name with only the subset letter changed (`S` to `F`, `O` to `G`; `config.json` → `cdn.tree.foilOf`). Where the wiki's row names the scan itself, as for Masterworks, `1x` is the clean image and the scan is `foil`.
- `wiki` is the path of the card's page on the wiki, taken from where the wiki stores the card's data (`Data:<page>/Data`), so it is the wiki's own page name.
- A Gemp blueprint with no wiki card has no record: the report lists it.

### Reprints

A physical printing of another card (a promo, an alternate image, a masterwork, a later set's reprint of the same card) is a record of its own, in the file of its own set:

```json
{
 "id": "LOTR-EN00S015",
 "reprintOf": "LOTR-EN03S121",
 "gemp_id": "0_15",
 "set": "0", "number": 15,
 "wiki": "/Legolas,_Son_of_Thranduil_(0P15)",
 "collInfo": "0P15", "rarity": "P",
 "revs": [
  {"revision": 0,
   "fields": {"lore": null},
   "images": {"1x": "/1X/EN/00/LOTR-EN00S015.0_card.jpg", "portrait": "/1X/EN/00/LOTR-EN00S015.0_portrait.jpg"}}
 ]
}
```

- `reprintOf` is the `id` of the card it is a printing of, as the wiki says (`ReprintBaseID`). That card lists it: `LOTR-EN03S121` has `"reprints": ["LOTR-EN00S015"]`. `reprintOf` always names a card in its own right, never another reprint.
- **A reprint has a revision 0 and no other, with only what the printing shows otherwise than its original**, and the printing's own `images`. The original it is measured against is the card with Decipher's errata applied: its revision 0 and every later revision whose `issuer` is `Decipher`.
  - a value in `fields` is the printing's own (another lore, a promo line, a reworded game text);
  - `null` says the original has a value there and this printing has none (a promo with no lore);
  - a field that isn't listed is the original's. With no `fields` at all, the printing reads as the original does.
- So a reprint as printed is its original with Decipher's revisions applied and the reprint's revision 0 laid over that. Text counts as the same whichever way its quotation marks and spaces are typed on the wiki.
- Errata are the original's. A later revision the wiki has of a reprint is left out, and the report lists it.
- `gemp_id` on a reprint is the ID of Gemp's copy of the card (`0_15`), where Gemp has one. `lang` is the reprint's own printings in other languages, and its `portrait` is there only where it differs from the original's.
- A reprint the wiki has no English printing of (a tournament foil printed only in other languages) has a revision 0 with nothing in it, and its printings under `lang`.
- A printing that was never physical has no record. It is listed on its card in `alts`:
  - one the wiki has (a prize image made for an online tournament), with its own `id`, `wiki` page, `subset`, `collInfo` and `images`, and its `gemp_id` where Gemp has one;
  - a Gemp ID of the card that no wiki card names and that has a picture of its own: the art cards Gemp has as copies of a card in `blueprintMapping.txt`, and a version of a card that was never printed (Soldier's Cache's 17S35). Its `id` is the ID its picture is named by (`LOTR-EN01U298`), with its `gemp_id` and `images`. Several can share an `id` (the prize versions of one piece of art): each after the first has a `revision`, as its picture's name does (`LOTR-EN01U178.2`).
- A Gemp ID no wiki card names that has no picture of its own, or that belongs to a card the wiki doesn't have, is not in the data: the report lists it.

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

`data/format-timeline.json` is the one file in `data/` the build doesn't write. decipher-map builds it from the
Decipher archive, the rules documents and this card data, writes it there (`[rulings] publish` in its config), and it
is committed by hand when it changes. It names cards by their `id` here.

The build reads it and lists in the report any card it names that the build doesn't have, or any revision a card
doesn't have; a timeline of a schema the build can't check (`cardbuild/timeline.py` → `SCHEMA`) is reported as that.
Its hash is one of the sources in `data/version.json`, so committing a new timeline makes the next scheduled check
rebuild, and with it the report.

## Exceptions

`aka.json` holds the cards' nicknames, by card `id`: `{"aka": {"LOTR-EN01S040": ["…"]}}`. An `id` that is no wiki card fails the build; a wiki card with no record in the data is listed in the report. Its hash is one of the sources in `data/version.json`, so committing a change makes the next scheduled check rebuild.

`overrides.json` holds one-off Gemp ID fixes the wiki can't express. Each rule must match exactly one English wiki card or the build fails, so a rule never silently stops applying. Today there's one: the online game's Gandalf, Powerful Guide (0W38), which the wiki gives no Gemp ID and Gemp has as 15_207.

`overrides.json` → `pictures` names the picture of a Gemp ID that no wiki card names and `blueprintMapping.txt` gives no picture for, so the ID can be listed in `alts` on its card. Each rule is `{gempId, picture, note}`, with the picture named as the mapping's third value would name it. Today there's one: Soldier's Cache. The card was printed as 18U58, which is the wiki's card and Gemp's `18_58`; Gemp's blueprint for it is `17_35`, the card as first laid out for a Rise of Saruman starter, which was never printed. The record has `gemp_id` `18_58`, and `17_35` is an `alt` of it under the picture `LOTR-EN17S035.0`. A rule fails the build once a wiki card names the ID or the mapping names a picture for it, or if the ID belongs to no wiki card.

`overrides.json` → `titles` lists wiki cards that are a printing of a Gemp card under another title, which the build would otherwise take for a wrong Gemp ID and leave out. Today there's one: `0_85`, the French promo of Beastly Olog-hai, which Gemp maps to `11_108`. Each rule is `{wiki, gempId, note}` and must name a wiki card carrying that Gemp ID, or the build fails.

`overrides.json` → `acknowledged` lists known differences between the wiki and Gemp that aren't errors (Gemp's own version labels, for instance). Each is `{gempId, field, note}`; the report moves matching entries to its "acknowledged" section instead of listing them as mismatches.

## The report

`data/report.md` compares every value the wiki and Gemp both describe: title, subtitle, uniqueness, card type, culture, side, twilight or shadow number, strength, vitality and resistance, ring-bearer, signet, site number and home sites, block, arrow direction, and the printed bonuses on possessions, artifacts, conditions and followers. It also lists Gemp's copies of a card that are neither a wiki card nor an art card to list on one, printings the wiki and Gemp place under different cards, later revisions of a reprint (left out), the reprints with no value where their original has one, Gemp keywords, races, item classes and event phases the wiki shows nowhere, game text whose numbers differ, wiki game text with paragraphs run together or markup left in it, the English cards, versions and alternate printings with no image in the tree, and wiki cards whose data isn't stored on `Data:<card page>/Data`. The comparison is of the card as Gemp plays it under each blueprint ID, revisions applied, so a PC erratum's values are compared with Gemp's errata blueprint; a difference there means the wiki's revision doesn't record what the erratum changed.
