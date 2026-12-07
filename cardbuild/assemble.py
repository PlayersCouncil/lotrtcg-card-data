"""Turns the wiki pull and the Gemp checkout into the dataset.

One record per card of the configured sets (Decipher's, the Hobbit Draft Game's and the V-sets'), under the
card's wiki ID without its revision (LOTR-EN01S050). A record says which card it is; the card itself is in
`revs`: revision 0 is the card as first printed, with every field, and each later revision has only what it
changes. A PC errata blueprint of Gemp's (51_50) is no record of its own: its ID is the `gemp_id` of the
revision it plays.
Card facts, revision history and each card's wiki page come from the wiki; Gemp supplies which IDs exist and
the alternate-ID mapping. Images are the CDN's files of the names the wiki gives (cardbuild.cdn).

Beside the records the build keeps `played`: each Gemp blueprint ID with the card as Gemp plays it under that
ID, revisions applied. That is what the report compares with Gemp's own definitions; it is not published.
"""
import collections
import difflib
import re
import unicodedata
import urllib.parse

from . import text
from .gemp import in_ranges, split_id

ISSUER_PC = "PC"
ISSUER_DECIPHER = "Decipher"
ISSUER_GEMP = "Gemp"
# Whose revisions make up a card under its own Gemp ID: Decipher's errata, and the corrections Gemp plays the card
# with that are neither Decipher's nor the PC's (a clause the print left out, say). The PC's errata are not among
# them: on Gemp those are a blueprint of their own (set + 50).
BASE_ISSUERS = frozenset({ISSUER_DECIPHER, ISSUER_GEMP})
# The wiki's issuer names that the dataset writes otherwise
ISSUER_NAMES = {"Player's Council": ISSUER_PC}


def issuer_of(release):
    """A release row's issuer as the dataset writes it, or None when the row names none."""
    issuer = release.get("Issuer") or None
    return ISSUER_NAMES.get(issuer, issuer)

# Wiki CardReleases fields carried into a version, and their dataset names.
# A blank field on a revision row means "unchanged from the previous revision".
VERSION_FIELDS = {
    "Title": "title", "Subtitle": "subtitle", "IsUnique": "unique", "Subtypes": "subtypes",
    "TwilightCost": "twilight", "Strength": "strength", "StrengthMod": "strengthMod",
    "Vitality": "vitality", "VitalityMod": "vitalityMod", "SiteNum": "siteNumber",
    "SiteNumMod": "siteNumberMod", "Resistance": "resistance", "ResistanceMod": "resistanceMod",
    "CanBearRing": "canBearRing", "Signet": "signet", "Block": "block", "ShadowNum": "shadowNumber",
    "ArrowDir": "arrowDirection", "GameText": "gameText", "Lore": "lore", "PromoText": "promoText",
    # Set on a revision only when an erratum changes it (CardType), or on allies and sites (HomeSites)
    "CardType": "type", "HomeSites": "homeSites",
}
INT_FIELDS = {"twilight", "strength", "vitality", "siteNumber", "resistance", "shadowNumber"}
BOOL_FIELDS = {"canBearRing"}
LIST_FIELDS = {"homeSites"}

# A revision removes a printed value by giving it explicitly as "none": 0 for a stat modifier, None for
# Signet, Block or ArrowDir (Template:Errata). A blank field means "unchanged". After layering, those
# explicit "none" values become null.
NONE_VALUES = {"strengthMod": {"0", "+0", "-0"}, "vitalityMod": {"0", "+0", "-0"}, "resistanceMod": {"0", "+0", "-0"},
               "siteNumberMod": {"0", "+0", "-0"}, "signet": {"None"}, "block": {"None"}, "arrowDirection": {"None"}}


def without_none_values(fields):
    return {k: (None if v is not None and str(v) in NONE_VALUES.get(k, ()) else v) for k, v in fields.items()}

# The subset letter inside a wiki card ID: LOTR-EN01 | S | 050.0
ID_SUBSET = re.compile(r"^[A-Z]+-[A-Z]{2}[0-9A-Z]{2}([A-Z])\d{3}\.")

# A set's PC errata are Gemp set number + 50: set 1's are set 51
ERRATA_SET_OFFSET = 50

# A wiki card ID in English, whatever the game: LOTR-EN01S050.0, HDG-EN30S043.0
ENGLISH_ID = re.compile(r"^[A-Z]+-EN")

# Wiki set IDs that differ from Gemp's set numbers
WIKI_SET_TO_GEMP = {"V0": 100, "V1": 101, "V2": 102, "V3": 103}


def fold(text):
    text = str(text or "").replace("•", "").replace("’", "'").replace("“", '"').replace("”", '"')
    text = " ".join(text.split()).lower()
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def letters(text):
    return re.sub(r"[^a-z]", "", fold(text))


# Wiki subsets that are printings only, never Gemp blueprints: foil and rare foil
IGNORED_SUBSETS = {"F", "RF"}

# A card's Cargo row is stored on the Data subpage of the card's own page, in the Data namespace:
# "Data:<card page>/Data". A few rows still sit on the subpage in the main namespace, "<card page>/Data".
DATA_PAGE = re.compile(r"^(Data:)?(.+)/Data$")
# The punctuation MediaWiki leaves as it is in a page address (wfUrlencode); everything else is percent-encoded
PAGE_ADDRESS_SAFE = ";@$!*(),/~:"


def page_path(title):
    """A wiki page as the path its address ends in, written as the wiki writes it: Slopes of Amon Hen (1U361) ->
    /Slopes_of_Amon_Hen_(1U361). The address is the wiki's page location (data/locations.json) and this path."""
    return "/" + urllib.parse.quote(title.replace(" ", "_"), safe=PAGE_ADDRESS_SAFE)



def same_title(a, b):
    """Same card name, allowing for typos on one side (Ruinous Hail / Ruinous Hall): those show up
    in the report as title mismatches instead of breaking the link between the two."""
    a, b = letters(a), letters(b)
    if a == b or (a and b and (a in b or b in a)):
        return True
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85


def dots(raw):
    """Uniqueness as the dataset writes it: how many copies of the card a player may have in play. 1 is a unique
    card (one dot before the title), 2 and 3 are the two- and three-dot cards, 4 is a card with no dot. Reads the
    wiki's 1 and 0 (unique or not), Gemp's true and false, and a number of dots from either."""
    text = str(raw).strip().lower()
    if text in ("2", "3", "4"):
        return int(text)
    return 1 if text in ("1", "true", "yes") else 4


def to_value(field, raw):
    # "None" (and a 0 modifier) is kept here so a revision can remove a printed value; layer() turns it into null
    if raw is None or raw == "":
        return None
    if field == "unique":
        return dots(raw)
    if field in INT_FIELDS:
        try:
            return int(raw)
        except ValueError:
            return raw
    if field in BOOL_FIELDS:
        return raw in ("1", "true", "True", "yes")
    if field in LIST_FIELDS:
        return [part.strip() for part in str(raw).split(",") if part.strip()]
    return raw


def wiki_gemp_ids(card):
    return [g for g in str(card.get("GEMP_ID") or "").replace(" ", "").split(",") if g]


def id_subset(wiki_id):
    """LOTR-EN01S050.1 -> S (the subset letter in the ID itself); None for an ID of another shape."""
    match = ID_SUBSET.match(wiki_id)
    return match.group(1) if match else None


def stem(wiki_id):
    """LOTR-EN01S050.1 -> LOTR-EN01S050 (the card without its revision)."""
    return wiki_id.rsplit(".", 1)[0]


class Build:
    def __init__(self, config, wiki, blueprints, mapping, cdn, overrides, batch_names, aka=None):
        self.config = config
        # Nicknames by card ID (aka.json)
        self.aka = aka or {}
        self.wiki = wiki
        self.blueprints = blueprints
        self.mapping = mapping
        self.cdn = cdn
        self.overrides = overrides
        self.batch_names = batch_names
        self.report = collections.defaultdict(list)
        self.card_ranges = config["sets"]["cards"]
        self.errata_ranges = config["sets"]["errata"]
        self._wiki_urls = {}

    # ---- wiki indexes ----

    def _index_wiki(self):
        self.cards_by_id = {card["ID"]: card for card in self.wiki["cards"]}
        self.releases_by_card = collections.defaultdict(list)
        self.releases_by_id = {release["ID"]: release for release in self.wiki["releases"]}
        for release in self.wiki["releases"]:
            self.releases_by_card[release["BaseCardID"]].append(release)
        self.english = [c for c in self.wiki["cards"] if ENGLISH_ID.match(c["ID"])]

    def _apply_overrides(self):
        for rule in self.overrides.get("gempIds", []):
            match = rule["match"]
            hits = [c for c in self.english if all(fold(c.get(_wiki_field(k))) == fold(v) for k, v in match.items())]
            if len(hits) != 1:
                raise RuntimeError(f"override {match} matched {len(hits)} English wiki cards, expected 1")
            card = hits[0]
            self.report["overridesApplied"].append({"wiki": card["ID"], "wikiGempId": card.get("GEMP_ID"), "gempId": rule["gempId"]})
            card["GEMP_ID"] = rule["gempId"]
        # Wiki cards known to carry another title than the Gemp card they are a printing of
        self.title_exceptions = set()
        for rule in self.overrides.get("titles", []):
            card = self.cards_by_id.get(rule["wiki"])
            if card is None or rule["gempId"] not in wiki_gemp_ids(card):
                raise RuntimeError(f"override titles: wiki card {rule['wiki']} with Gemp ID {rule['gempId']} not found")
            self.title_exceptions.add((rule["wiki"], rule["gempId"]))

    def _assign_cards(self):
        """Gemp base ID -> the wiki card for it, plus the wiki's other printings of it (alts)."""
        self.wiki_for = {}
        self.alts_for = collections.defaultdict(list)
        candidates = collections.defaultdict(list)
        for card in self.english:
            for gemp_id in wiki_gemp_ids(card):
                if not split_id(gemp_id):
                    self.report["unusableGempId"].append({"wiki": card["ID"], "gempId": gemp_id})
                    continue
                base = self.mapping.get(gemp_id, gemp_id)
                blueprint = self.blueprints.get(base)
                if blueprint is None:
                    if self._wanted(base):
                        self.report["wikiOnly"].append({"wiki": card["ID"], "title": card["Title"], "gempId": gemp_id})
                    continue
                if (card["ID"], gemp_id) in self.title_exceptions:
                    self.report["overridesApplied"].append({
                        "wiki": card["ID"], "gempId": gemp_id, "wikiTitle": card["Title"], "gempTitle": blueprint.get("title")})
                elif not same_title(card["Title"], blueprint.get("title")):
                    self.report["wrongGempId"].append({
                        "wiki": card["ID"], "wikiTitle": card["Title"], "gempId": gemp_id, "gempTitle": blueprint.get("title")})
                    continue
                candidates[base].append((gemp_id, card))
        for base, found in candidates.items():
            # The card whose own Gemp ID is the base, standard subset first; the rest are other printings.
            # Where two rows both say subset S, the one whose ID says so is the standard one.
            found.sort(key=lambda pair: (pair[0] != base, pair[1]["Subset"] != "S", id_subset(pair[1]["ID"]) != "S", pair[1]["ID"]))
            self.wiki_for[base] = found[0][1]
            base_portrait = self._base_portrait(found[0][1])
            for gemp_id, card in found[1:]:
                alt = {"id": stem(card["ID"]), **self._wiki_url(card), "gemp_id": gemp_id, "subset": card["Subset"],
                       "collInfo": card["CollInfo"]}
                release = self._base_release(card) or {}
                images = self._images(release, base_portrait)
                if images:
                    alt["images"] = images
                # Kept beside the alt for the report: its wiki card and the card image file the wiki gives for it
                self.alts_for[base].append((alt, card["ID"], release.get("ImageFilename") or None))
        for card in self.english:
            # Foil (F) and rare foil (RF) printings never get Gemp blueprints of their own (Ketura, 2026-11-01)
            if card.get("Subset") in IGNORED_SUBSETS:
                continue
            if not wiki_gemp_ids(card) and card.get("IsPlayable") == "1":
                self.report["wikiWithoutGempId"].append({"wiki": card["ID"], "title": card["Title"]})

    def _wiki_url(self, card):
        """{"wiki": the path of the card's wiki page}, from the page its row is stored on; {} when that isn't a Data
        subpage. A row stored anywhere but Data:<card page>/Data is listed in the report."""
        if card["ID"] not in self._wiki_urls:
            match = DATA_PAGE.match(card.get("Page") or "")
            url = page_path(match.group(2)) if match else None
            if not match or not match.group(1):
                self.report["oddDataPage"].append({"wiki": card["ID"], "storedOn": card.get("Page") or None, "page": url})
            self._wiki_urls[card["ID"]] = {"wiki": url} if url else {}
        return self._wiki_urls[card["ID"]]

    def _has_errata_set(self, set_number):
        return in_ranges(set_number + ERRATA_SET_OFFSET, self.errata_ranges)

    def _wanted(self, blueprint_id):
        parts = split_id(blueprint_id)
        return parts is not None and (in_ranges(parts[0], self.card_ranges) or in_ranges(parts[0], self.errata_ranges))

    # ---- versions ----

    def _revisions(self, card):
        """English rows of this card (same subset as the card), in revision order."""
        rows = [r for r in self.releases_by_card.get(card["ID"], []) if r["LanguageCode"] == "EN" and stem(r["ID"]) == stem(card["ID"])]
        return sorted(rows, key=lambda r: int(r["Revision"] or 0))

    def _base_release(self, card):
        """The card's English revision-0 row, if the wiki has one."""
        rows = self._revisions(card)
        return rows[0] if rows and int(rows[0]["Revision"] or 0) == 0 else None

    def _base_portrait(self, card):
        """The portrait file name of the card's base version (English revision 0)."""
        release = self._base_release(card)
        return (release.get("PortraitFilename") or None) if release else None

    def _batch(self, release):
        issuer, date = issuer_of(release) or "", release.get("ReleaseDate") or ""
        if not issuer or not date or issuer == ISSUER_GEMP:      # a Gemp correction is not part of an errata batch
            return None
        key = ("pc" if issuer == ISSUER_PC else "decipher" if issuer == ISSUER_DECIPHER else letters(issuer)) + "-" + date
        self.batches.setdefault(key, {"id": key, "issuer": issuer, "releaseDate": date, "name": self.batch_names.get(key), "cards": 0})
        self.batches[key]["cards"] += 1
        return key

    def _versions(self, card):
        versions = []
        base_portrait = self._base_portrait(card)
        for release in self._revisions(card):
            changes = {}
            for wiki_field, field in VERSION_FIELDS.items():
                value = to_value(field, release.get(wiki_field))
                if value is not None:
                    changes[field] = value
            # The report reads the text as the wiki has it, so tidying here hides no fault from it
            wiki_text, tagged = changes.get("gameText"), release.get("TaggedGameText")
            if wiki_text:
                changes["gameText"] = text.tidy(wiki_text)
                if tagged and not text.same_words(wiki_text, tagged):
                    self.report["gameTextFields"].append({"wiki": release["ID"], "GameText": wiki_text, "TaggedGameText": text.from_tagged(tagged)})
            revision = int(release["Revision"] or 0)
            issuer = issuer_of(release)
            if revision > 0 and not issuer:
                self.report["revisionWithoutIssuer"].append({"wiki": release["ID"]})
            version = {
                "wikiId": release["ID"],
                "revision": revision,
                "issuer": issuer if revision > 0 else None,
                "releaseDate": release.get("ReleaseDate") or None,
                "batch": self._batch(release) if revision > 0 else None,
                "fields": changes,
                "wikiText": wiki_text,
            }
            # The base version has no portrait to inherit; a later one shows only a portrait of its own
            images = self._images(release, base_portrait if revision > 0 else None)
            if images:
                version["images"] = images
            versions.append(version)
            if revision > 0 and issuer == ISSUER_DECIPHER and not release.get("ReleaseDate"):
                self.report["decipherErrataWithoutDate"].append(release["ID"])
        return versions

    @staticmethod
    def layer(versions, issuers):
        """The card as of the last version from these issuers (revision 0 always applies)."""
        current = {}
        last = None
        for version in versions:
            if version["revision"] > 0 and version["issuer"] not in issuers:
                continue
            current.update(version["fields"])
            last = version
        return without_none_values(current), last

    # ---- images ----

    def _images(self, release, inherited_portrait):
        """A release row's images in the CDN tree: its card image in each size, the foil scan of it, and its
        portrait when the row names one other than inherited_portrait (the base version's). The card image is
        the clean one even when the row names the foil scan. None when the tree has none of them."""
        images = {}
        shown, foil = self.cdn.clean_and_foil(release.get("ImageFilename"))
        for size in ("1x", "2x", "4x"):
            url = self.cdn.url(size, shown)
            if url:
                images[size] = url
        if foil:
            images["foil"] = self.cdn.url("1x", foil)
        portrait = release.get("PortraitFilename") or None
        if portrait and portrait != inherited_portrait:
            url = self.cdn.url("1x", portrait)
            if url:
                images["portrait"] = url
        return images or None

    def _no_image(self, what, gemp_id, wiki_id, file, images):
        """Report a card, revision or alt without a standard-size image; file is the name the wiki gives."""
        if not (images or {}).get("1x"):
            self.report["noImage"].append({"gempId": gemp_id, "wikiId": wiki_id, "file": file, "what": what})

    # ---- printings in other languages ----

    def _lang(self, card):
        """The card's printings in other languages: {language: {fields, images}}. `fields` is what differs from
        English and `images` the printing's own, each only where the wiki has it: a language with neither is one
        the card is known to be printed in and nothing more. A language's printings (standard, foil, a later
        revision) are one entry: the standard printing's values first, the latest revision of each."""
        out = {}
        base_portrait = self._base_portrait(card)
        rows = [r for r in self.releases_by_card.get(card["ID"], []) if r["LanguageCode"] != "EN"]
        for release in sorted(rows, key=lambda r: (r["LanguageCode"], id_subset(r["ID"]) != "S", id_subset(r["ID"]) or "",
                                                   -int(r["Revision"] or 0), r["ID"])):
            entry = out.setdefault(release["LanguageCode"], {"fields": {}, "images": {}})
            for wiki_field in ("Title", "Subtitle", "GameText", "Lore", "PromoText"):
                value = release.get(wiki_field)
                if wiki_field == "GameText":  # other languages have theirs in TaggedGameText
                    value = text.from_tagged(release.get("TaggedGameText") or "") or text.tidy(value or "")
                if value:
                    entry["fields"].setdefault(VERSION_FIELDS[wiki_field], value)
            for kind, url in (self._images(release, base_portrait) or {}).items():
                entry["images"].setdefault(kind, url)
        return {language: {key: value for key, value in out[language].items() if value} for language in sorted(out)}

    # ---- records ----

    def _card_fields(self, card):
        """What the wiki's Cards row says of the card as a card to play: the start of its revision 0."""
        return {
            "culture": {"Site": None, "": None}.get(card.get("Culture"), card.get("Culture")),
            "side": {"None": None, "": None}.get(card.get("Side"), card.get("Side")),
            "type": card.get("CardType") or None,
        }

    def _gemp_dots(self, blueprint_id, card, versions):
        """A two- or three-dot card: the wiki records only unique or not, so the number of dots is Gemp's,
        wherever one of the card's wiki rows says "unique". Once the wiki gives a number itself, that stands
        and nothing is taken from Gemp."""
        gemp = self.blueprints[blueprint_id].get("unique")
        if any(version["fields"].get("unique") in (2, 3) for version in versions):
            return  # the wiki counts this card's dots itself
        rows = [version for version in versions if version["fields"].get("unique") == 1]
        if rows and gemp in (2, 3) and gemp is not True:
            for version in rows:
                version["fields"]["unique"] = gemp
            self.report["uniqueFromGemp"].append({"gempId": blueprint_id, "wiki": card["ID"], "unique": gemp})

    def run(self):
        """(records, batches): the records by wiki ID, and the errata batches. Also sets self.played."""
        for card_id in self.aka:
            if card_id not in {stem(card["ID"]) for card in self.wiki["cards"]}:
                raise RuntimeError(f"aka.json names {card_id}, which is no wiki card")
        self._index_wiki()
        self._apply_overrides()
        self._assign_cards()
        self.batches = {}
        self.played = {}
        reprints = collections.defaultdict(list)
        for alternate, base in self.mapping.items():
            reprints[base].append(alternate)

        records = {}
        placed = set()
        for blueprint_id in sorted(self.blueprints, key=lambda b: split_id(b)):
            set_number, number = split_id(blueprint_id)
            if not in_ranges(set_number, self.card_ranges) or blueprint_id in self.mapping:
                continue  # an alternate of another blueprint is listed on that one
            card = self.wiki_for.get(blueprint_id)
            if card is None:
                self.report["gempOnly"].append({"gempId": blueprint_id, "title": self.blueprints[blueprint_id].get("title")})
                continue
            errata_id = f"{set_number + ERRATA_SET_OFFSET}_{number}"
            if errata_id not in self.blueprints or not in_ranges(set_number + ERRATA_SET_OFFSET, self.errata_ranges):
                errata_id = None
            record = self._card(blueprint_id, set_number, number, card, errata_id, reprints)
            if record["id"] in records:
                raise RuntimeError(f"{record['id']} is the wiki card of both {records[record['id']]['gemp_id']} and {blueprint_id}")
            records[record["id"]] = record
            placed.add(errata_id)
        for blueprint_id in sorted(self.blueprints, key=lambda b: split_id(b)):
            # A PC errata blueprint whose card has no record has nowhere to go
            if in_ranges(split_id(blueprint_id)[0], self.errata_ranges) and blueprint_id not in placed:
                self.report["gempOnly"].append({"gempId": blueprint_id, "title": self.blueprints[blueprint_id].get("title")})
        return records, sorted(self.batches.values(), key=lambda b: (b["releaseDate"], b["id"]))

    def _card(self, blueprint_id, set_number, number, card, errata_id, reprints):
        """The record of one wiki card, and what Gemp plays under its blueprint IDs (self.played)."""
        versions = self._versions(card)
        base = versions[0] if versions and versions[0]["revision"] == 0 else None
        self._gemp_dots(blueprint_id, card, versions)
        facts = self._card_fields(card)
        record = {"id": stem(card["ID"]), "gemp_id": blueprint_id, "set": str(set_number), "number": number,
                  **self._wiki_url(card), "aka": self.aka.get(stem(card["ID"])) or None,
                  "collInfo": card.get("CollInfo") or None, "rarity": card.get("Rarity") or None}
        record = {key: value for key, value in record.items() if value is not None}

        # The errata blueprint plays the card with every revision applied, so its ID goes on the last revision.
        # Without a PC revision on the wiki there is no revision that is the erratum.
        played_by_errata, errata_version = None, None
        if errata_id and any(version["issuer"] == ISSUER_PC for version in versions):
            played_by_errata, errata_version = self.layer(versions, BASE_ISSUERS | {ISSUER_PC})
        elif errata_id:
            self.report["pcErrataMissingOnWiki"].append({"gempId": errata_id, "wiki": card["ID"]})

        # Revision 0 is the whole card as first printed. A card the wiki has no revision 0 row for still gets one,
        # from its Cards row, so `revs` always starts at the printed card.
        if base:
            printed, _ = self.layer([base], ())
        else:
            printed = {"title": card.get("Title") or None, "subtitle": card.get("Subtitle") or None}
            self._no_image("card", blueprint_id, card["ID"], None, None)
        standing = {**facts, **printed}
        first = {"revision": 0, "fields": {key: value for key, value in standing.items() if value is not None}}
        if base and base.get("images"):
            first["images"] = base["images"]
        revs = [first]
        for version in versions:
            self._no_image("version" if version["revision"] else "card", blueprint_id, version["wikiId"],
                           self._file(version), version.get("images"))
            if version is base:
                continue
            rev = {key: version[key] for key in ("revision", "issuer", "releaseDate", "batch") if version[key] is not None}
            if version is errata_version:
                rev["gemp_id"] = errata_id
            # `standing` is the card before the revision, to tell what the revision changes
            rev["fields"] = self._changes(standing, version["fields"])
            if version.get("images"):
                rev["images"] = version["images"]
            revs.append(rev)
        record["revs"] = revs

        # A set whose PC errata are blueprints of their own (set 1's are set 51) leaves them to those.
        # Any other set (the V-sets, the Hobbit Draft Game) has its PC revisions in the card itself.
        issuers = BASE_ISSUERS if self._has_errata_set(set_number) else BASE_ISSUERS | {ISSUER_PC}
        current, _ = self.layer(versions, issuers)
        self.played[blueprint_id] = {"id": blueprint_id, "kind": "card", "wikiId": card["ID"], **facts, **current,
                                     "versions": versions}
        if errata_version:
            self.played[errata_id] = {"id": errata_id, "kind": "errata", "wikiId": card["ID"],
                                      "wikiVersion": errata_version["wikiId"], **facts, **played_by_errata}

        lang = self._lang(card)
        if lang:
            record["lang"] = lang
        if reprints.get(blueprint_id):
            record["reprints"] = sorted(reprints[blueprint_id], key=split_id)
        alts = []
        for alt, wiki_id, file in self.alts_for.get(blueprint_id, []):
            alts.append({key: value for key, value in alt.items() if value is not None})
            self._no_image("alt", alt["gemp_id"], wiki_id, file, alt.get("images"))
        if alts:
            record["alts"] = alts
        return record

    @staticmethod
    def _changes(standing, fields):
        """The fields of a revision row that differ from the card as it stood, and `standing` brought up to the
        revision. The wiki's rows repeat values that stay as they were; a value given as "none" (NONE_VALUES)
        on a card that has none changes nothing either."""
        changed = {}
        for field, value in fields.items():
            now = without_none_values({field: value})[field]
            if standing.get(field) != now:
                changed[field] = value
            standing[field] = now
        return changed

    def _file(self, version):
        """The card image file name the wiki gives for a version."""
        return self.releases_by_id[version["wikiId"]].get("ImageFilename") or None


def _wiki_field(name):
    return {"title": "Title", "subtitle": "Subtitle", "culture": "Culture", "set": "SetNum", "collInfo": "CollInfo"}.get(name, name)


def set_file(set_number):
    """The data file for a Gemp set: 01.json for Decipher sets and the Hobbit Draft Game's, V01.json for V-set 1
    (Gemp set 101)."""
    number = int(set_number)
    if number >= 100:
        return f"V{number - 100:02d}.json"
    return f"{number:02d}.json"


def _set_kind(number, wiki_set):
    """pc: a V-set. decipher: an official set. fan: any other set the wiki has (the Hobbit Draft Game)."""
    if number >= 100:
        return "pc"
    return "decipher" if wiki_set["official"] else "fan"


def build_sets(wiki_sets, records):
    """Sets in the dataset, named from the wiki."""
    by_number = {}
    for row in wiki_sets:
        number = WIKI_SET_TO_GEMP.get(row["ID"])
        if number is None and row["ID"].isdigit():
            number = int(row["ID"])
        if number is None:
            continue
        by_number[number] = {
            "set": str(number), "wikiSet": row["ID"], "name": row["Name"], "abbreviation": row.get("Abbr") or None,
            "creator": row.get("Creator") or None, "releaseDate": row.get("ReleaseDate") or None,
            "official": row.get("IsOfficial") == "1",
        }
    present = sorted({int(r["set"]) for r in records.values()})
    sets = []
    for number in present:
        if number in by_number:
            entry = dict(by_number[number], kind=_set_kind(number, by_number[number]))
        else:
            entry = {"set": str(number), "wikiSet": None, "name": None, "kind": "unknown"}
        entry["cards"] = sum(1 for r in records.values() if r["set"] == str(number))
        entry["file"] = "cards/" + set_file(number)
        sets.append(entry)
    return sets
