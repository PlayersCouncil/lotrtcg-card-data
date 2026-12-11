"""Turns the wiki pull and the Gemp checkout into the dataset.

One record per wiki card, under the card's wiki ID without its revision (LOTR-EN01S050), whether or not Gemp has
the card. A record says which card it is; the card itself is in `revs`: revision 0 is the card as first printed,
with every field, and each later revision has only what it changes.

A physical printing of another card (the wiki's ReprintBaseID: a promo, an alternate image, a later set's reprint)
is a record too, with `reprintOf` naming its original. It has a revision 0 and no other, with only what the
printing shows otherwise than the original as Decipher's errata left it, and the original lists it in `reprints`.
A printing that was never physical is listed on its original instead, in `alts`: the wiki's, and the art cards
Gemp has as copies of a card under a picture of their own.

Card facts, revision history, which card is a printing of which and each card's wiki page come from the wiki. Gemp
supplies which blueprint IDs exist and which are copies of which: a record's `gemp_id` is the ID the wiki card
names, where Gemp has it, and a PC errata blueprint of Gemp's (51_50) is the `gemp_id` of the revision it plays.
Images are the CDN's files of the names the wiki gives (cardbuild.cdn).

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
# The maker of the Hobbit Draft Game, who issues that game's revisions
ISSUER_ENOLA = "Enola"
# Every issuer the data writes (the schema's list). A revision of any other is listed in the report.
ISSUERS = (ISSUER_DECIPHER, ISSUER_PC, ISSUER_GEMP, ISSUER_ENOLA)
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

# The wiki's words for "the card has no such value": 0 for a stat modifier, None for Signet, Block, ArrowDir or
# Subtypes (Template:Errata). A revision removes a printed value by giving one; a blank field says nothing, which
# on a revision row means "unchanged". The build reads each as the null it stands for, and writes null.
NONE_WORDS = {"strengthMod": {"0", "+0", "-0"}, "vitalityMod": {"0", "+0", "-0"}, "resistanceMod": {"0", "+0", "-0"},
              "siteNumberMod": {"0", "+0", "-0"}, "signet": {"None"}, "block": {"None"}, "arrowDirection": {"None"},
              "subtypes": {"None"}}


def says_none(field, raw):
    """Whether a wiki row's value for the field is the wiki's word for "no such value" (NONE_WORDS)."""
    return raw is not None and str(raw).strip() in NONE_WORDS.get(field, ())

# Every field of a card, in the order the data writes them: what the Cards row says, then the release row's
FIELDS = list(dict.fromkeys(["culture", "side", "type", *VERSION_FIELDS.values()]))

# The subset letter inside a wiki card ID: LOTR-EN01 | S | 050.0
ID_SUBSET = re.compile(r"^[A-Z]+-[A-Z]{2}[0-9A-Z]{2}([A-Z])\d{3}\.")

# A set's PC errata are Gemp set number + 50: set 1's are set 51
ERRATA_SET_OFFSET = 50

# A wiki card ID in English, whatever the game: LOTR-EN01S050.0, HDG-EN30S043.0
ENGLISH_ID = re.compile(r"^[A-Z]+-EN")

# A wiki card ID's set and number: LOTR-EN | 01 | S | 050 | .0
ID_PARTS = re.compile(r"^[A-Z]+-[A-Z]{2}([0-9A-Z]{2})[A-Z](\d{3})(?:\.|$)")
# A wiki ID with its revision, as blueprintMapping.txt names a copy's own picture: LOTR-EN01U298.0
PICTURE_ID = re.compile(r"^[A-Z]+-[A-Z]{2}[0-9A-Z]{2}[A-Z]\d{3}\.(\d+)$")
# A V-set's wiki ID: V1 is Gemp set 101
V_SET = re.compile(r"^V(\d+)$")
V_SET_OFFSET = 100


def gemp_set(set_id):
    """A wiki set's number in Gemp: the same number for a numbered set, 101 for V1. None for a set of another
    name, which Gemp has no number for."""
    set_id = str(set_id)
    if set_id.isdigit():
        return int(set_id)
    match = V_SET.match(set_id)
    return V_SET_OFFSET + int(match.group(1)) if match else None


def card_set(card):
    """The wiki set a card is in (1, V1): its SetNum, or the set in its ID where the row has none."""
    if card.get("SetNum"):
        return card["SetNum"]
    in_id = ID_PARTS.match(card["ID"]).group(1)
    return str(int(in_id)) if in_id.isdigit() else in_id


def card_number(card):
    """A card's number in its set and subset: its CardNum, or the number in its ID where the row has none."""
    number = str(card.get("CardNum") or "")
    return int(number) if number.isdigit() else int(ID_PARTS.match(card["ID"]).group(2))


def is_physical(card):
    """Whether the card was ever printed, as the wiki's IsPhysical says."""
    return card.get("IsPhysical") == "1"


def record_order(record):
    """Where a record goes in its set's file: the standard subset first, then each other subset, by number."""
    letter = id_subset(record["id"] + ".") or ""
    return letter != "S", letter, record["number"], record["id"]


def set_order(set_id):
    """Sets in the order Gemp numbers them (so the V-sets come last), then any set Gemp has no number for."""
    number = gemp_set(set_id)
    return number is None, number or 0, str(set_id)


def _as_typed(value):
    return " ".join(value.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').split())


def same_value(ours, theirs):
    """Whether a printing's value is its original's. Text is the same whichever way its quotation marks and
    spaces were typed on the wiki."""
    if isinstance(ours, str) and isinstance(theirs, str):
        return _as_typed(ours) == _as_typed(theirs)
    return ours == theirs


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
    """A wiki row's value as the data writes it; None for a blank, which says nothing. A row's word for "no such
    value" is not a value: says_none() tells those, and the build keeps them as an explicit null."""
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
    def __init__(self, config, wiki, blueprints, mapping, cdn, overrides, batch_names, aka=None, pictures=None):
        self.config = config
        # Gemp alternate ID -> the wiki's name for that copy's own picture, where blueprintMapping.txt gives one
        self.pictures = pictures or {}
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
        self._originals = {}
        self._overridden_gemp_ids = set()
        self._versions_of = {}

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
            # The ID the wiki gave is still one a wiki card names: Gemp's copy under it is not a copy the wiki lacks
            self._overridden_gemp_ids.update(wiki_gemp_ids(card))
            card["GEMP_ID"] = rule["gempId"]
        # The picture of a Gemp ID that blueprintMapping.txt names none for (overrides.json: pictures)
        for rule in self.overrides.get("pictures", []):
            gemp_id, picture = rule["gempId"], rule["picture"]
            if gemp_id not in self.blueprints and gemp_id not in self.mapping:
                raise RuntimeError(f"override pictures: Gemp has no {gemp_id}")
            if gemp_id in self.pictures:
                raise RuntimeError(f"override pictures: blueprintMapping.txt names a picture for {gemp_id} itself now: remove the rule")
            if not PICTURE_ID.match(picture) or picture in self.cards_by_id:
                raise RuntimeError(f"override pictures: {picture} for {gemp_id} must be a picture's ID (LOTR-EN17S035.0) that is no wiki card's")
            self.pictures = {**self.pictures, gemp_id: picture}
        # Wiki cards known to carry another title than the Gemp card they are a printing of
        self.title_exceptions = set()
        for rule in self.overrides.get("titles", []):
            card = self.cards_by_id.get(rule["wiki"])
            if card is None or rule["gempId"] not in wiki_gemp_ids(card):
                raise RuntimeError(f"override titles: wiki card {rule['wiki']} with Gemp ID {rule['gempId']} not found")
            self.title_exceptions.add((rule["wiki"], rule["gempId"]))

    def _assign_gemp(self):
        """Where Gemp comes into it. gemp_of: the Gemp ID each wiki card is under, where it names one Gemp has.
        A printing of another card names its own alternate ID, which blueprintMapping.txt maps to the blueprint
        of the card it copies. card_of: the wiki card Gemp plays under each blueprint."""
        self.gemp_of = {}
        self.card_of = {}
        named = set(self._overridden_gemp_ids)
        candidates = collections.defaultdict(list)
        for card in self.wiki["cards"]:
            for gemp_id in wiki_gemp_ids(card):
                named.add(gemp_id)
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
                self.gemp_of.setdefault(card["ID"], gemp_id)
        for base, found in candidates.items():
            # The card whose own Gemp ID is the blueprint's. Where several say so, a card in its own right comes
            # before a printing of another, and the standard subset first (by the ID's letter where two rows
            # both say S).
            own = sorted((card for gemp_id, card in found if gemp_id == base),
                         key=lambda card: (self._is_reprint(card), card["Subset"] != "S", id_subset(card["ID"]) != "S", card["ID"]))
            if not own:
                # No wiki card names the blueprint itself. Where one card in its own right names a copy of it, that
                # card is what Gemp plays under the blueprint: the wiki and Gemp differ only on which of the two
                # IDs is the card and which the copy.
                cards = {card["ID"]: card for _, card in found if not self._is_reprint(card)}
                if len(cards) == 1:
                    self.card_of[base] = next(iter(cards.values()))
                continue
            self.card_of[base] = own[0]
            for card in own[1:]:
                if not self._is_reprint(card):
                    self.report["sharedGempId"].append({"gempId": base, "wiki": card["ID"], "playedAs": own[0]["ID"]})
        for card in self.wiki["cards"]:
            # Gemp's mapping and the wiki's ReprintBaseID should name the same original
            copied = self.mapping.get(self.gemp_of.get(card["ID"]))
            gemp_card = self.card_of.get(copied)
            original = self._original(card)
            if gemp_card is not None and gemp_card is not card and original is not gemp_card:
                self.report["reprintMismatch"].append({
                    "wiki": card["ID"], "gempId": self.gemp_of[card["ID"]], "gempCopyOf": copied, "gempCard": gemp_card["ID"],
                    "wikiReprintOf": original["ID"] if original is not None else None})
        # A Gemp ID no wiki card names, of a card the wiki has: a copy (blueprintMapping.txt) of the card's
        # blueprint, or the blueprint itself where the wiki card names a copy of it. One with a picture of its own
        # is listed on the card, in `alts`: the same card under other art, or as a version that was never printed.
        # Without a picture to tell it by, or without a wiki card to list it on, only the report can say of it.
        self.art_of = collections.defaultdict(list)
        unnamed = [(alternate, base, self.card_of.get(base)) for alternate, base in self.mapping.items()]
        unnamed += [(base, None, card) for base, card in self.card_of.items()]
        listed = set()
        for gemp_id, copy_of, card in unnamed:
            if gemp_id in named or not self._wanted(gemp_id):
                continue
            if card is not None and self._original(card) is not None:
                card = self._original(card)
            picture = self.pictures.get(gemp_id)
            if card is not None and picture and PICTURE_ID.match(picture) and picture not in self.cards_by_id:
                self.art_of[card["ID"]].append((gemp_id, picture))
                listed.add(gemp_id)
            else:
                self.report["gempCopyWithoutWikiCard"].append({
                    "gempId": gemp_id, "copyOf": copy_of, "wiki": card["ID"] if card is not None else None,
                    "title": self.blueprints.get(copy_of or gemp_id, {}).get("title"), "picture": picture})
        for rule in self.overrides.get("pictures", []):
            # A rule that no longer does anything fails the build, as every override does
            if rule["gempId"] in named:
                raise RuntimeError(f"override pictures: a wiki card names {rule['gempId']} now: remove the rule")
            if rule["gempId"] not in listed:
                raise RuntimeError(f"override pictures: {rule['gempId']} is the Gemp ID of no wiki card's")
            self.report["overridesApplied"].append({"gempId": rule["gempId"], "picture": rule["picture"]})
        for card in self.english:
            # Foil (F) and rare foil (RF) printings never get Gemp blueprints of their own (Ketura, 2026-11-01)
            if card.get("Subset") in IGNORED_SUBSETS:
                continue
            if not wiki_gemp_ids(card) and card.get("IsPlayable") == "1":
                self.report["wikiWithoutGempId"].append({"wiki": card["ID"], "title": card["Title"]})

    # ---- printings of another card ----

    @staticmethod
    def _is_reprint(card):
        return bool(card.get("ReprintBaseID")) and card["ReprintBaseID"] != card["ID"]

    def _original(self, card):
        """The card this one is a printing of (the wiki's ReprintBaseID), or None for a card in its own right.
        The wiki points every printing straight at its original; a pointer at another printing is followed to
        the original and listed in the report, and so is a pointer at no card."""
        if card["ID"] not in self._originals:
            seen, current = {card["ID"]}, card
            while self._is_reprint(current):
                target = self.cards_by_id.get(current["ReprintBaseID"])
                if target is None:
                    self.report["reprintOfUnknown"].append({"wiki": card["ID"], "reprintOf": current["ReprintBaseID"]})
                    break
                if target["ID"] in seen:
                    raise RuntimeError(f"the wiki's ReprintBaseID of {card['ID']} leads back to {target['ID']}")
                seen.add(target["ID"])
                current = target
            else:
                if current is not card and card["ReprintBaseID"] != current["ID"]:
                    self.report["reprintOfReprint"].append({
                        "wiki": card["ID"], "reprintOf": card["ReprintBaseID"], "original": current["ID"]})
            self._originals[card["ID"]] = None if current is card else current
        return self._originals[card["ID"]]

    def _blueprint_id(self, card):
        """The Gemp blueprint that is this card: its own, or for a printing of another card that card's."""
        gemp_id = self.gemp_of.get(card["ID"])
        if gemp_id:
            return self.mapping.get(gemp_id, gemp_id)
        original = self._original(card)
        return self._blueprint_id(original) if original is not None else None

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

    def _portrait(self, card):
        """The portrait a later revision or another language of the card shows unless it names one of its own:
        the card's base version's, or for a printing of another card with none of its own, its original's."""
        original = self._original(card)
        return self._base_portrait(card) or (self._base_portrait(original) if original is not None else None)

    def _batch(self, release):
        issuer, date = issuer_of(release) or "", release.get("ReleaseDate") or ""
        if not issuer or not date or issuer == ISSUER_GEMP:      # a Gemp correction is not part of an errata batch
            return None
        key = ("pc" if issuer == ISSUER_PC else "decipher" if issuer == ISSUER_DECIPHER else letters(issuer)) + "-" + date
        self.batches.setdefault(key, {"id": key, "issuer": issuer, "releaseDate": date, "name": self.batch_names.get(key), "cards": 0})
        self.batches[key]["cards"] += 1
        return key

    def _versions(self, card, inherited_portrait=None, printed_only=False):
        """The card's English rows as revisions, in order, each with the fields its row gives and its images.
        inherited_portrait is the portrait a printing of another card would show without one of its own.
        printed_only leaves out every row after revision 0 (and lists it in the report): a reprint is a printing,
        and errata are the original's."""
        versions = []
        base_portrait = self._base_portrait(card) or inherited_portrait
        for release in self._revisions(card):
            if printed_only and int(release["Revision"] or 0) > 0:
                self.report["reprintRevisionIgnored"].append({"wiki": release["ID"], "reprintOf": card["ReprintBaseID"]})
                continue
            # What the row gives: a value, or null where it says the card has no such value. A blank gives nothing.
            changes = {}
            for wiki_field, field in VERSION_FIELDS.items():
                raw = release.get(wiki_field)
                if says_none(field, raw):
                    changes[field] = None
                    continue
                value = to_value(field, raw)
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
            elif revision > 0 and issuer not in ISSUERS:
                self.report["unknownIssuer"].append({"wiki": release["ID"], "issuer": issuer})
            version = {
                "wikiId": release["ID"],
                "revision": revision,
                "issuer": issuer if revision > 0 else None,
                "releaseDate": release.get("ReleaseDate") or None,
                "batch": self._batch(release) if revision > 0 else None,
                "fields": changes,
                "wikiText": wiki_text,
            }
            # Revision 0 shows its portrait unless it is the one inherited; a later one shows only a portrait of its own
            images = self._images(release, base_portrait if revision > 0 else inherited_portrait)
            if images:
                version["images"] = images
            versions.append(version)
            if revision > 0 and issuer == ISSUER_DECIPHER and not release.get("ReleaseDate"):
                self.report["decipherErrataWithoutDate"].append(release["ID"])
        return versions

    @staticmethod
    def layer(versions, issuers):
        """The card as of the last version from these issuers (revision 0 always applies). A field a version
        removed is there as None."""
        current = {}
        last = None
        for version in versions:
            if version["revision"] > 0 and version["issuer"] not in issuers:
                continue
            current.update(version["fields"])
            last = version
        return current, last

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
        base_portrait = self._portrait(card)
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

    def _card_versions(self, card):
        """The card's revisions (see _versions), worked out once. A printing of another card shows a portrait only
        where it has one other than its original's."""
        if card["ID"] not in self._versions_of:
            original = self._original(card)
            versions = self._versions(card, self._base_portrait(original) if original is not None else None,
                                      printed_only=original is not None)
            if original is None:
                if self.gemp_of.get(card["ID"]):
                    self._gemp_dots(self._blueprint_id(card), card, versions)
            else:
                # The wiki's rows say only unique or not: a printing of a two- or three-dot card has its original's dots
                dots = self._printed(original).get("unique")
                if dots in (2, 3) and not any(version["fields"].get("unique") in (2, 3) for version in versions):
                    for version in versions:
                        if version["fields"].get("unique") == 1:
                            version["fields"]["unique"] = dots
            self._versions_of[card["ID"]] = versions
        return self._versions_of[card["ID"]]

    def _printed(self, card):
        """A card in its own right as first printed: every field of its revision 0. A card the wiki has no
        revision 0 row for has what its Cards row says."""
        versions = self._card_versions(card)
        if versions and versions[0]["revision"] == 0:
            printed, _ = self.layer(versions[:1], ())
        else:
            printed = {"title": card.get("Title") or None, "subtitle": card.get("Subtitle") or None}
        return {**self._card_fields(card), **printed}

    def _reprint_baseline(self, original):
        """What a reprint is measured against: its original with every erratum of Decipher's applied. The PC's
        errata and Gemp's corrections are not part of it: no Decipher printing shows those."""
        current, _ = self.layer(self._card_versions(original), {ISSUER_DECIPHER})
        return {**self._printed(original), **current}

    def run(self):
        """(records, batches): the records by wiki ID, and the errata batches. Also sets self.played."""
        for card_id in self.aka:
            if card_id not in {stem(card["ID"]) for card in self.wiki["cards"]}:
                raise RuntimeError(f"aka.json names {card_id}, which is no wiki card")
        self._index_wiki()
        self._apply_overrides()
        self._assign_gemp()
        self.batches = {}
        self.played = {}
        self.placed = set()
        # A card's other printings: the physical ones are records of their own (the card's `reprints`), the
        # rest are listed on the card (its `alts`)
        self.reprints_of = collections.defaultdict(list)
        self.alts_of = collections.defaultdict(list)
        for card in self.wiki["cards"]:
            original = self._original(card)
            if original is not None:
                (self.reprints_of if is_physical(card) else self.alts_of)[original["ID"]].append(card)

        records = {}
        for card in sorted(self.wiki["cards"], key=lambda card: card["ID"]):
            original = self._original(card)
            if original is not None and not is_physical(card):
                continue  # listed on its original
            record = self._card(card) if original is None else self._reprint(card, original)
            if record["id"] in records:
                raise RuntimeError(f"two wiki cards are {record['id']}")
            records[record["id"]] = record
        for blueprint_id in sorted(self.blueprints, key=lambda b: split_id(b)):
            set_number, _ = split_id(blueprint_id)
            if in_ranges(set_number, self.card_ranges):
                # A copy of another blueprint is that blueprint's card; any other needs a wiki card of its own
                if blueprint_id not in self.mapping and blueprint_id not in self.card_of:
                    self.report["gempOnly"].append({"gempId": blueprint_id, "title": self.blueprints[blueprint_id].get("title")})
            elif in_ranges(set_number, self.errata_ranges) and blueprint_id not in self.placed:
                # A PC errata blueprint whose card has no record has nowhere to go
                self.report["gempOnly"].append({"gempId": blueprint_id, "title": self.blueprints[blueprint_id].get("title")})
        return records, sorted(self.batches.values(), key=lambda b: (b["releaseDate"], b["id"]))

    def _head(self, card, original=None):
        """What says which card a record is: everything but the card itself (`revs`) and its other printings."""
        record = {"id": stem(card["ID"]), "reprintOf": stem(original["ID"]) if original is not None else None,
                  "gemp_id": self.gemp_of.get(card["ID"]), "set": card_set(card), "number": card_number(card),
                  **self._wiki_url(card), "aka": self.aka.get(stem(card["ID"])) or None,
                  "collInfo": card.get("CollInfo") or None, "rarity": card.get("Rarity") or None}
        return {key: value for key, value in record.items() if value is not None}

    def _report_no_image(self, card, versions):
        """Report the card's revisions that have no image, revision 0 included."""
        for version in versions:
            self._no_image("version" if version["revision"] else "card", self.gemp_of.get(card["ID"]), version["wikiId"],
                           self._file(version), version.get("images"))

    def _later_revs(self, versions, standing, errata_version, errata_id):
        """The revisions after revision 0, each with only what it changes of the card as it stood (`standing`,
        which is brought up to each revision in turn)."""
        revs = []
        for version in versions:
            if version["revision"] == 0:
                continue
            rev = {key: version[key] for key in ("revision", "issuer", "releaseDate", "batch") if version[key] is not None}
            if errata_version is not None and version is errata_version:
                rev["gemp_id"] = errata_id
            rev["fields"] = self._changes(standing, version["fields"])
            if version.get("images"):
                rev["images"] = version["images"]
            revs.append(rev)
        return revs

    def _card(self, card):
        """The record of a card in its own right, and what Gemp plays under its blueprint IDs (self.played)."""
        gemp_id = self.gemp_of.get(card["ID"])
        # The blueprint Gemp plays this card as: the card's own ID, or the blueprint that ID is a copy of
        blueprint_id = self._blueprint_id(card)
        plays = blueprint_id is not None and self.card_of.get(blueprint_id) is card
        versions = self._card_versions(card)
        base = versions[0] if versions and versions[0]["revision"] == 0 else None
        facts = self._card_fields(card)
        record = self._head(card)

        # The errata blueprint plays the card with every revision applied, so its ID goes on the last revision.
        # Without a PC revision on the wiki there is no revision that is the erratum.
        errata_id, played_by_errata, errata_version = None, None, None
        if plays:
            set_number, number = split_id(blueprint_id)
            errata_id = f"{set_number + ERRATA_SET_OFFSET}_{number}"
            if errata_id not in self.blueprints or not self._has_errata_set(set_number):
                errata_id = None
            self.placed.add(errata_id)
        if errata_id and any(version["issuer"] == ISSUER_PC for version in versions):
            played_by_errata, errata_version = self.layer(versions, BASE_ISSUERS | {ISSUER_PC})
        elif errata_id:
            self.report["pcErrataMissingOnWiki"].append({"gempId": errata_id, "wiki": card["ID"]})

        # Revision 0 is the whole card as first printed. A card the wiki has no revision 0 row for still gets one,
        # from its Cards row, so `revs` always starts at the printed card.
        if not base:
            self._no_image("card", gemp_id, card["ID"], None, None)
        standing = self._printed(card)
        first = {"revision": 0, "fields": {key: value for key, value in standing.items() if value is not None}}
        if base and base.get("images"):
            first["images"] = base["images"]
        self._report_no_image(card, versions)
        record["revs"] = [first, *self._later_revs(versions, standing, errata_version, errata_id)]

        if plays:
            # A set whose PC errata are blueprints of their own (set 1's are set 51) leaves them to those.
            # Any other set (the V-sets, the Hobbit Draft Game) has every revision in the card itself, whoever
            # issued it.
            issuers = BASE_ISSUERS if self._has_errata_set(split_id(blueprint_id)[0]) else {version["issuer"] for version in versions}
            current, _ = self.layer(versions, issuers)
            self.played[blueprint_id] = {"id": blueprint_id, "kind": "card", "wikiId": card["ID"], **facts, **current, "versions": versions}
            if errata_version:
                self.played[errata_id] = {"id": errata_id, "kind": "errata", "wikiId": card["ID"],
                                          "wikiVersion": errata_version["wikiId"], **facts, **played_by_errata}

        lang = self._lang(card)
        if lang:
            record["lang"] = lang
        reprints = sorted(stem(reprint["ID"]) for reprint in self.reprints_of.get(card["ID"], []))
        if reprints:
            record["reprints"] = reprints
        alts = []
        base_portrait = self._base_portrait(card)
        for printing in sorted(self.alts_of.get(card["ID"], []), key=lambda printing: printing["ID"]):
            alt = {"id": stem(printing["ID"]), **self._wiki_url(printing), "gemp_id": self.gemp_of.get(printing["ID"]),
                   "subset": printing["Subset"], "collInfo": printing["CollInfo"]}
            release = self._base_release(printing) or {}
            images = self._images(release, base_portrait)
            if images:
                alt["images"] = images
            alts.append({key: value for key, value in alt.items() if value is not None})
            self._no_image("alt", alt.get("gemp_id"), printing["ID"], release.get("ImageFilename") or None, images)
        for gemp_copy, picture in self.art_of.get(card["ID"], []):
            # A Gemp ID of the card that is no wiki card: known by that ID and its picture, which is named as a
            # wiki ID would be
            file = picture + "_card.jpg"
            alt = {"id": stem(picture), "revision": int(PICTURE_ID.match(picture).group(1)) or None, "gemp_id": gemp_copy}
            images = self._images({"ImageFilename": file}, base_portrait)
            if images:
                alt["images"] = images
            alts.append({key: value for key, value in alt.items() if value is not None})
            self._no_image("alt", gemp_copy, picture, file, images)
        if alts:
            record["alts"] = sorted(alts, key=lambda alt: (alt["id"], alt.get("revision", 0)))
        return record

    def _reprint(self, card, original):
        """The record of a physical printing of another card. It says which card it is and has its own images and
        languages; of the card itself it has a revision 0 and no other, with only what this printing shows
        otherwise than the original (_reprint_baseline): a value of its own, or null for a value the original has
        and this printing doesn't."""
        versions = self._card_versions(card)
        base = versions[0] if versions and versions[0]["revision"] == 0 else None
        record = self._head(card, original)
        standing = self._reprint_baseline(original)
        first = {"revision": 0}
        if base:
            printed, _ = self.layer([base], ())
            printed = {**self._card_fields(card), **printed}
            differs = {}
            for field in FIELDS:
                if same_value(printed.get(field), standing.get(field)):
                    continue
                differs[field] = printed.get(field)
                if printed.get(field) is None:
                    self.report["reprintWithoutValue"].append({"wiki": card["ID"], "reprintOf": original["ID"], "field": field})
            if differs:
                first["fields"] = differs
            if base.get("images"):
                first["images"] = base["images"]
        else:
            self._no_image("card", self.gemp_of.get(card["ID"]), card["ID"], None, None)
        self._report_no_image(card, versions)
        record["revs"] = [first]
        lang = self._lang(card)
        if lang:
            record["lang"] = lang
        return record

    @staticmethod
    def _changes(standing, fields):
        """The fields of a revision row that differ from the card as it stood, and `standing` brought up to the
        revision. The wiki's rows repeat values that stay as they were, and a row that says "none" of a value
        the card doesn't have changes nothing either. A value the revision removes is None."""
        changed = {}
        for field, value in fields.items():
            if standing.get(field) != value:
                changed[field] = value
            standing[field] = value
        return changed

    def _file(self, version):
        """The card image file name the wiki gives for a version."""
        return self.releases_by_id[version["wikiId"]].get("ImageFilename") or None


def _wiki_field(name):
    return {"title": "Title", "subtitle": "Subtitle", "culture": "Culture", "set": "SetNum", "collInfo": "CollInfo"}.get(name, name)


def set_file(set_id):
    """The data file of a wiki set: 01.json for set 1, V01.json for V1."""
    prefix, number = re.match(r"^(\D*)(\d*)$", str(set_id)).groups()
    return f"{prefix}{int(number):02d}.json" if number else f"{prefix}.json"


def _set_kind(set_id, official):
    """pc: a V-set. decipher: an official set. fan: any other set the wiki has (the Hobbit Draft Game)."""
    if V_SET.match(str(set_id)):
        return "pc"
    return "decipher" if official else "fan"


def build_sets(wiki_sets, records):
    """The sets the records are in, named from the wiki."""
    by_id = {row["ID"]: row for row in wiki_sets}
    counts = collections.Counter(record["set"] for record in records.values())
    sets = []
    for set_id in sorted(counts, key=set_order):
        row = by_id.get(set_id)
        number = gemp_set(set_id)
        entry = {"set": set_id, "gemp_set": str(number) if number is not None else None}
        if row is None:
            entry.update(name=None, kind="unknown")
        else:
            official = row.get("IsOfficial") == "1"
            entry.update(name=row["Name"], abbreviation=row.get("Abbr") or None, creator=row.get("Creator") or None,
                         releaseDate=row.get("ReleaseDate") or None, official=official, kind=_set_kind(set_id, official))
        entry["cards"] = counts[set_id]
        entry["file"] = "cards/" + set_file(set_id)
        sets.append(entry)
    return sets
