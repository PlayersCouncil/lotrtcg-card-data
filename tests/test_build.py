"""The build against small fixtures (tests/fixtures): no network."""
import copy
import json
import pathlib

import pytest

from cardbuild import assemble, cdn, gemp, report, text

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
WIKI = "https://wiki.lotrtcgpc.net/wiki/"
CONFIG = {"wiki": {"pages": WIKI}, "sets": {"cards": [[0, 19], [30, 33], [100, 149]], "errata": [[50, 69]]}}
TREE = {"prefix": "wiki/", "sizes": {"1x": "1X", "2x": "2X", "4x": "4X"}}
CDN = "https://cdn.lotrtcgpc.net/"
# Soldier's Cache: the wiki's card is Gemp's 18_58, and Gemp's blueprint 17_35 is a version that was never printed
OVERRIDES = {"pictures": [{"gempId": "17_35", "picture": "LOTR-EN17S035.0"}]}


def run(overrides=OVERRIDES):
    wiki = json.loads((FIXTURES / "wiki.json").read_text(encoding="utf-8"))
    blueprints = gemp.load_blueprints(FIXTURES / "gemp" / "cards")
    mapping = gemp.load_mapping(FIXTURES / "gemp" / "blueprintMapping.txt")
    index = cdn.Cdn(json.loads((FIXTURES / "manifest.json").read_text()), CDN, TREE)
    build = assemble.Build(CONFIG, wiki, blueprints, mapping, index, overrides, {"pc-2024-12-06": "2024 Yuletide"})
    records, batches = build.run()
    return build, records, batches, blueprints


@pytest.fixture(scope="module")
def built():
    return run()


def wiki_fixture():
    return json.loads((FIXTURES / "wiki.json").read_text(encoding="utf-8"))


def build_from(wiki, blueprints=None, overrides=OVERRIDES, aka=None):
    """A build of a changed wiki pull (and blueprints), with the fixtures' mapping and image tree."""
    index = cdn.Cdn(json.loads((FIXTURES / "manifest.json").read_text()), CDN, TREE)
    build = assemble.Build(CONFIG, wiki, blueprints or gemp.load_blueprints(FIXTURES / "gemp" / "cards"),
                           gemp.load_mapping(FIXTURES / "gemp" / "blueprintMapping.txt"), index, overrides, {}, aka)
    records, _ = build.run()
    return build, records


LEGOLAS, AXE, CACHE, BILBO = "LOTR-EN01S050", "LOTR-EN01S003", "LOTR-EN18S058", "HDG-EN30S043"
# The promo printing of Legolas (a reprint), and two wiki cards Gemp has no blueprint for
PROMO, WRONG, NO_GEMP = "LOTR-EN00S013", "LOTR-EN01A003", "LOTR-EN01S900"


def test_a_record_says_which_card_and_revision_0_is_the_card_as_first_printed(built):
    _, records, _, _ = built
    assert set(records) == {LEGOLAS, AXE, CACHE, BILBO, PROMO, WRONG, NO_GEMP}  # every wiki card
    legolas = records[LEGOLAS]
    assert legolas["id"] == LEGOLAS and legolas["gemp_id"] == "1_50"
    assert list(legolas) == ["id", "gemp_id", "set", "number", "wiki", "rarity", "revs", "lang", "reprints"]
    first, later = legolas["revs"]
    assert first["revision"] == 0 and later["revision"] == 1
    assert set(first) == {"revision", "fields", "images"}  # no issuer, date or batch: it is the printing
    assert first["fields"] == {"culture": "Elven", "side": "Free Peoples", "type": "Companion", "title": "Legolas",
                               "subtitle": "Greenleaf", "unique": 1, "twilight": 2, "strength": 6, "vitality": 3,
                               "gameText": "Archer.", "lore": "And I too will go."}
    axe = records[AXE]["revs"]
    assert axe[0]["fields"]["gameText"] == "Old text."  # Decipher's erratum is a later revision
    assert axe[1]["issuer"] == "Decipher" and axe[1]["fields"] == {"gameText": "Decipher errata text."}
    for record in records.values():
        assert record["revs"][0]["revision"] == 0
        assert not {"kind", "source", "wikiId", "wikiUrl", "errataId", "errataOf", "wikiVersion", "versions", "translations",
                    "title", "gameText", "type", "culture", "side", "unique", "images"} & set(record)
        assert None not in record.values() and [] not in record.values()


def test_set_and_number_are_the_wikis(built):
    _, records, _, _ = built
    assert (records[LEGOLAS]["set"], records[LEGOLAS]["number"]) == ("1", 50)
    assert (records[PROMO]["set"], records[PROMO]["number"]) == ("0", 13)  # the promo set, though its Gemp copy is 0_13 of 1_50
    assert (records[CACHE]["gemp_id"], records[CACHE]["set"], records[CACHE]["number"]) == ("18_58", "18", 58)
    # A row with no SetNum or CardNum is placed by its ID
    assert assemble.card_set({"ID": "LOTR-ENV1S007.0"}) == "V1" and assemble.card_number({"ID": "LOTR-ENV1S007.0"}) == 7
    assert assemble.card_set({"ID": "LOTR-EN01S050.0", "SetNum": ""}) == "1"
    assert [assemble.gemp_set(s) for s in ("0", "19", "V0", "V3", "m1")] == [0, 19, 100, 103, None]


def test_a_card_gemp_does_not_have_is_a_record_all_the_same(built):
    build, records, _, _ = built
    card = records[NO_GEMP]
    assert "gemp_id" not in card and card["revs"][0]["fields"]["title"] == "No Gemp Id"
    assert not any(played["wikiId"] == "LOTR-EN01S900.0" for played in build.played.values())


def test_errata_blueprint_is_the_gemp_id_of_the_revision_it_plays(built):
    build, records, _, _ = built
    first, revision = records[LEGOLAS]["revs"]
    assert revision["gemp_id"] == "51_50" and "gemp_id" not in first
    assert not any(record.get("gemp_id") == "51_50" for record in records.values())  # no record of its own
    assert "gemp_id" not in records[AXE]["revs"][1]  # Decipher's erratum is played under the card's own ID


def test_what_gemp_plays_under_each_id_has_the_revisions_applied(built):
    build, _, _, _ = built
    assert build.played["1_50"]["gameText"] == "Archer."  # the PC revision belongs to 51_50, not here
    assert build.played["1_3"]["gameText"] == "Decipher errata text."  # Decipher's own errata does apply
    errata = build.played["51_50"]
    assert errata["kind"] == "errata" and errata["gameText"] == "Archer. Errata."
    assert errata["twilight"] == 2  # blank on the revision row: inherited from revision 0
    assert errata["wikiVersion"] == "LOTR-EN01S050.1"


def test_revs_and_batches(built):
    _, records, batches, _ = built
    _, revision = records[LEGOLAS]["revs"]
    assert revision["revision"] == 1 and "wikiId" not in revision
    assert revision["issuer"] == "PC" and revision["batch"] == "pc-2024-12-06"
    assert revision["fields"] == {"gameText": "Archer. Errata."}
    assert {b["id"]: b["name"] for b in batches} == {"decipher-2001-11-20": None, "pc-2024-12-06": "2024 Yuletide"}
    assert {b["id"]: b["issuer"] for b in batches} == {"decipher-2001-11-20": "Decipher", "pc-2024-12-06": "PC"}


def test_a_later_revision_lists_only_what_it_changes():
    wiki = wiki_fixture()
    row = next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S050.1")
    # The wiki's row repeats the cost and says "no signet" of a card that never had one
    row.update(TwilightCost="2", Signet="None", Strength="7")
    _, records = build_from(wiki)
    assert records[LEGOLAS]["revs"][1]["fields"] == {"strength": 7, "gameText": "Archer. Errata."}
    standing = {"signet": "Frodo", "twilight": 2}
    assert assemble.Build._changes(standing, {"signet": None, "twilight": 2}) == {"signet": None}  # a removal is a change
    assert standing == {"signet": None, "twilight": 2}
    assert assemble.Build._changes(standing, {"signet": None}) == {}
    # Subtypes the same way: the revision that removes them gives null, and saying so again changes nothing
    standing = {"subtypes": "Maneuver"}
    assert assemble.Build._changes(standing, {"subtypes": None}) == {"subtypes": None} and standing == {"subtypes": None}
    assert assemble.Build._changes(standing, {"subtypes": None}) == {}
    assert assemble.Build._changes(standing, {"subtypes": "Support Area"}) == {"subtypes": "Support Area"}


def test_a_revision_that_removes_a_value_gives_null_not_the_wikis_word():
    wiki = wiki_fixture()
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S050.0").update(Signet="Aragorn", StrengthMod="+1")
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S050.1").update(Signet="None", StrengthMod="0", Block="None")
    build, records = build_from(wiki)
    first, later = records[LEGOLAS]["revs"]
    assert first["fields"]["signet"] == "Aragorn" and first["fields"]["strengthMod"] == "+1"
    # null for what the revision removes; nothing for the block the card never had
    assert later["fields"] == {"strengthMod": None, "signet": None, "gameText": "Archer. Errata."}
    assert build.played["51_50"]["signet"] is None and build.played["1_50"]["signet"] == "Aragorn"
    # Revision 0 saying "None" is a card without the value: the field is left out, as any value a card lacks
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S050.0").update(Signet="None", StrengthMod="")
    _, records = build_from(wiki)
    first, later = records[LEGOLAS]["revs"]
    assert "signet" not in first["fields"] and later["fields"] == {"gameText": "Archer. Errata."}
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((FIXTURES.parent.parent / "schema" / "card-set.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate({"set": "1", "cards": [records[LEGOLAS]]}, schema)


def test_a_revision_without_subtypes_reaches_gemps_comparison_as_none():
    wiki = wiki_fixture()
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S003.0")["Subtypes"] = "Skirmish"
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S003.1")["Subtypes"] = "None"
    build, records = build_from(wiki)
    first, later = records[AXE]["revs"]
    assert first["fields"]["subtypes"] == "Skirmish" and later["fields"]["subtypes"] is None
    assert build.played["1_3"]["subtypes"] is None  # Decipher's revision applies under the card's own ID
    # A reprint is measured against that: one with no subtype shows no difference, one with the old subtype does
    for subtypes, expected in (("", None), ("None", None), ("Skirmish", {"subtypes": "Skirmish"})):
        wiki_with_reprint = reprint_of_axe(wiki_fixture(), "Decipher errata text.")
        next(r for r in wiki_with_reprint["releases"] if r["ID"] == "LOTR-EN01S003.0")["Subtypes"] = "Skirmish"
        next(r for r in wiki_with_reprint["releases"] if r["ID"] == "LOTR-EN01S003.1")["Subtypes"] = "None"
        next(r for r in wiki_with_reprint["releases"] if r["ID"] == "LOTR-EN01A003.0")["Subtypes"] = subtypes
        _, records = build_from(wiki_with_reprint)
        assert records[WRONG]["revs"][0].get("fields") == expected


def test_errata_blueprint_without_a_pc_revision_on_the_wiki_is_reported():
    wiki = wiki_fixture()
    wiki["releases"] = [r for r in wiki["releases"] if r["ID"] != "LOTR-EN01S050.1"]
    build, records = build_from(wiki)
    assert [rev["revision"] for rev in records[LEGOLAS]["revs"]] == [0] and "51_50" not in build.played
    assert build.report["pcErrataMissingOnWiki"] == [{"gempId": "51_50", "wiki": "LOTR-EN01S050.0"}]


def test_errata_blueprint_whose_card_has_no_record_is_reported():
    blueprints = gemp.load_blueprints(FIXTURES / "gemp" / "cards")
    blueprints["51_99"] = dict(blueprints["1_99"])
    build, records = build_from(wiki_fixture(), blueprints)
    assert {"gempId": "51_99", "title": "Gemp Only Card"} in build.report["gempOnly"]
    assert {"gempId": "51_50", "title": "Legolas"} not in build.report["gempOnly"]


# An image is its path in the CDN's tree; the tree's address is in locations.json
EN01 = "/{}/EN/01/LOTR-EN01S050.{}"


def test_images_in_every_size_the_tree_has(built):
    _, records, _, _ = built
    first, later = records[LEGOLAS]["revs"]
    assert first["images"] == {"1x": EN01.format("1X", "0_card.jpg"), "2x": EN01.format("2X", "0_card.jpg"),
                               "4x": EN01.format("4X", "0_card.jpg"), "portrait": EN01.format("1X", "0_portrait.jpg")}
    # 1x and 4x only; the portrait the revision repeats is revision 0's, so it isn't repeated here
    assert later["images"] == {"1x": EN01.format("1X", "1_card.jpg"), "4x": EN01.format("4X", "1_card.jpg")}
    # 1x only; the portrait the wiki names isn't in the tree
    assert records[CACHE]["revs"][0]["images"] == {"1x": "/1X/EN/18/LOTR-EN18S058.0_card.jpg"}


def test_images_left_out_when_the_tree_has_no_file(built):
    _, records, _, _ = built
    assert len(records[AXE]["revs"]) == 2 and all("images" not in rev for rev in records[AXE]["revs"])


def test_lang_is_by_language(built):
    _, records, _, _ = built
    # The German printing has an image in the tree; the French one has none
    assert records[LEGOLAS]["lang"] == {
        "DE": {"fields": {"lore": "Und auch ich"}, "images": {"1x": "/1X/DE/01/LOTR-DE01S050.0_card.jpg"}},
        "FR": {"fields": {"lore": "Et moi aussi"}}}
    assert "lang" not in records[AXE]


def test_a_language_is_one_entry_whatever_its_printings():
    wiki = wiki_fixture()
    german = next(r for r in wiki["releases"] if r["ID"] == "LOTR-DE01S050.0")
    german["Subtitle"] = "Grünblatt"
    # The foil printing says nothing new but its promo text: the standard printing's values stand
    wiki["releases"].append({**german, "ID": "LOTR-DE01F050.0", "Subtitle": "Folie", "PromoText": "Promo", "ImageFilename": ""})
    # A printing known to exist and nothing more
    wiki["releases"].append({**german, "ID": "LOTR-IT01F050.0", "LanguageCode": "IT", "Subtitle": "", "Lore": "", "ImageFilename": ""})
    _, records = build_from(wiki)
    lang = records[LEGOLAS]["lang"]
    assert lang["DE"]["fields"] == {"subtitle": "Grünblatt", "lore": "Und auch ich", "promoText": "Promo"}
    assert lang["DE"]["images"] == {"1x": "/1X/DE/01/LOTR-DE01S050.0_card.jpg"}
    assert lang["IT"] == {} and list(lang) == ["DE", "FR", "IT"]


def test_a_language_printed_in_two_revisions_shows_the_later():
    wiki = wiki_fixture()
    german = next(r for r in wiki["releases"] if r["ID"] == "LOTR-DE01S050.0")
    wiki["releases"].append({**german, "ID": "LOTR-DE01S050.1", "Revision": "1", "Lore": "Neu.", "ImageFilename": ""})
    _, records = build_from(wiki)
    assert records[LEGOLAS]["lang"]["DE"]["fields"] == {"lore": "Neu."}


def test_a_reprint_has_its_own_images_and_a_portrait_only_of_its_own(built):
    _, records, _, _ = built
    assert records[PROMO]["revs"][0]["images"] == {"1x": "/1X/EN/00/LOTR-EN00S013.0_card.jpg",
                                                   "portrait": "/1X/EN/00/LOTR-EN00S013.0_portrait.jpg"}
    wiki = wiki_fixture()
    # A reprint whose row names its original's portrait shows none
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN00S013.0")["PortraitFilename"] = "LOTR-EN01S050.0_portrait.jpg"
    _, records = build_from(wiki)
    assert records[PROMO]["revs"][0]["images"] == {"1x": "/1X/EN/00/LOTR-EN00S013.0_card.jpg"}


def test_only_an_overriding_portrait_gives_a_variant_images():
    build = assemble.Build(CONFIG, {}, {}, {}, cdn.Cdn(json.loads((FIXTURES / "manifest.json").read_text()), CDN, TREE), {}, {})
    row = {"ImageFilename": "", "PortraitFilename": "LOTR-EN00S013.0_portrait.jpg"}
    assert build._images(row, "LOTR-EN01S050.0_portrait.jpg") == {"portrait": "/1X/EN/00/LOTR-EN00S013.0_portrait.jpg"}
    assert build._images(row, "LOTR-EN00S013.0_portrait.jpg") is None


def test_no_image_report(built):
    build, _, _, _ = built
    entries = build.report["noImage"]
    assert {"gempId": "1_3", "wikiId": "LOTR-EN01S003.0", "file": None, "what": "card"} in entries
    assert {"gempId": "1_3", "wikiId": "LOTR-EN01S003.1", "file": "LOTR-EN01S003.1_card.jpg", "what": "version"} in entries
    # English only: the French printing has no file in the tree but isn't listed
    assert not any(e["wikiId"].startswith("LOTR-FR") for e in entries)
    # A Gemp blueprint with no wiki card is in the report's gempOnly, not here
    assert not any(e["gempId"] in ("1_50", "51_50", "17_35", "1_99") for e in entries)
    assert "noImage" in dict(report.SECTIONS)


def tree(*paths):
    """A manifest holding these file paths."""
    root = {}
    for path in paths:
        node = root
        *folders, name = path.split("/")
        for folder in folders:
            node = node.setdefault("d", {}).setdefault(folder, {})
        node.setdefault("f", []).append([name, 1, 1])
    return {"hash": "x", "root": root}


def test_foil_scans_sit_beside_the_clean_image():
    files = ["wiki/1X/EN/12/LOTR-EN12S079.0_card.jpg", "wiki/1X/EN/12/LOTR-EN12F079.0_card.jpg",
             "wiki/1X/EN/12/LOTR-EN12O079.0_card.jpg", "wiki/1X/EN/12/LOTR-EN12G079.0_card.jpg",
             "wiki/4X/EN/12/LOTR-EN12O079.0_card.jpg", "wiki/1X/EN/15/LOTR-EN15G060.0_card.jpg",
             "wiki/1X/EN/01/LOTR-EN01S050.1_card.jpg"]
    foils = dict(TREE, foilOf={"S": "F", "O": "G"})
    build = assemble.Build(CONFIG, {}, {}, {}, cdn.Cdn(tree(*files), CDN, foils), {}, {})
    at = "/1X/EN/12/LOTR-EN12"
    # A row naming the scan shows the clean image, in every size it has, and lists the scan as foil
    assert build._images({"ImageFilename": "LOTR-EN12G079.0_card.jpg"}, None) == {
        "1x": at + "O079.0_card.jpg", "4x": "/4X/EN/12/LOTR-EN12O079.0_card.jpg", "foil": at + "G079.0_card.jpg"}
    # A clean image gets the scan of its foil printing
    assert build._images({"ImageFilename": "LOTR-EN12S079.0_card.jpg"}, None) == {"1x": at + "S079.0_card.jpg", "foil": at + "F079.0_card.jpg"}
    # No counterpart in the tree: the file stands for itself, and nothing is called a foil
    assert build._images({"ImageFilename": "LOTR-EN15G060.0_card.jpg"}, None) == {"1x": "/1X/EN/15/LOTR-EN15G060.0_card.jpg"}
    assert build._images({"ImageFilename": "LOTR-EN01S050.1_card.jpg"}, None) == {"1x": "/1X/EN/01/LOTR-EN01S050.1_card.jpg"}
    # A row naming a file the tree does not hold has no images, whatever sits beside that name
    assert build._images({"ImageFilename": "LOTR-EN01F050.1_card.jpg"}, None) is None
    assert build._images({"ImageFilename": "LOTR-EN12S080.0_card.jpg"}, None) is None


def test_images_are_found_by_name_in_their_size_folder_only():
    index = cdn.Cdn(tree("wiki/4X/EN/01/a.jpg", "wiki/other/b.jpg", "cards/c.jpg", "wiki/1X/EN/01/d.jpg"), CDN, TREE)
    assert index.url("4x", "a.jpg") == "/4X/EN/01/a.jpg"
    assert index.url("1x", "a.jpg") is None
    assert index.url("1x", "b.jpg") is None and index.url("1x", "c.jpg") is None
    assert index.url("1x", "d.jpg") == "/1X/EN/01/d.jpg"
    assert index.url("1x", None) is None


def test_a_name_twice_in_one_size_folder_fails():
    cdn.Cdn(tree("wiki/1X/EN/01/a.jpg", "wiki/4X/EN/01/a.jpg"), CDN, TREE)  # different sizes: fine
    with pytest.raises(RuntimeError, match="a.jpg is in wiki/1X/ twice"):
        cdn.Cdn(tree("wiki/1X/EN/01/a.jpg", "wiki/1X/DE/01/a.jpg"), CDN, TREE)


def with_prize_printing(wiki):
    """The fixtures with a printing of Bilbo that was never physical: a prize image under the card's own Gemp ID."""
    bilbo = next(c for c in wiki["cards"] if c["ID"] == "HDG-EN30S043.0")
    wiki["cards"].append({**bilbo, "ID": "HDG-EN30A043.0", "Subset": "A", "CollInfo": "30P43", "IsPhysical": "0",
                          "ReprintBaseID": "HDG-EN30S043.0", "Page": "Data:Bilbo, Expert Burglar (30P43)/Data"})
    row = next(r for r in wiki["releases"] if r["ID"] == "HDG-EN30S043.0")
    wiki["releases"].append({**row, "ID": "HDG-EN30A043.0", "BaseCardID": "HDG-EN30A043.0", "Subset": "A",
                             "ImageFilename": "HDG-EN30S043.1_card.jpg", "PromoText": "Champion 2019"})
    return wiki


def test_a_reprint_is_a_record_with_only_what_it_shows_otherwise(built):
    build, records, _, _ = built
    promo = records[PROMO]
    assert list(promo) == ["id", "reprintOf", "gemp_id", "set", "number", "wiki", "rarity", "revs"]
    assert promo["reprintOf"] == LEGOLAS and promo["gemp_id"] == "0_13"  # the ID of Gemp's copy
    assert records[LEGOLAS]["reprints"] == [PROMO] and "alts" not in records[LEGOLAS]
    (first,) = promo["revs"]
    # Its row repeats the card; what is left is the promo line it adds and the lore it doesn't have
    assert first["fields"] == {"lore": None, "promoText": "Promo line."}
    assert build.report["reprintWithoutValue"] == [{"wiki": "LOTR-EN00S013.0", "reprintOf": "LOTR-EN01S050.0", "field": "lore"}]
    assert "0_13" not in build.played  # Gemp plays its copy as the original: there is nothing of its own to compare
    assert "reprints" not in records[AXE] and "alts" not in records[AXE]  # left out when there are none
    for record in records.values():
        assert not {"image", "wikiImage", "alternates", "printings"} & set(record)
        assert all(reprint in records and records[reprint]["reprintOf"] == record["id"] for reprint in record.get("reprints", []))


def test_a_reprint_that_shows_nothing_otherwise_has_no_fields():
    wiki = wiki_fixture()
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN00S013.0").update(Lore="And  I too will go.", PromoText="")
    _, records = build_from(wiki)
    assert set(records[PROMO]["revs"][0]) == {"revision", "images"}  # the same lore, however its spaces were typed


def test_the_same_text_typed_another_way_is_no_difference():
    assert assemble.same_value("“Elendil’s Valor”", "\"Elendil's  Valor\"")
    assert not assemble.same_value("High-King of Gondor", "High-king of Gondor")
    assert assemble.same_value(4, 4) and not assemble.same_value(4, "4") and assemble.same_value(None, None)


def test_a_reprint_has_revision_0_only():
    wiki = wiki_fixture()
    promo = next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN00S013.0")
    promo["GameText"] = "Archer. Promo wording."
    wiki["releases"].append({**promo, "ID": "LOTR-EN00S013.1", "Revision": "1", "Issuer": "Decipher", "ReleaseDate": "2002-09-03",
                             "GameText": "Archer.", "PromoText": "", "ImageFilename": "", "PortraitFilename": ""})
    build, records = build_from(wiki)
    (first,) = records[PROMO]["revs"]  # errata are the original's: the reprint's later row is left out, and reported
    assert first["fields"] == {"gameText": "Archer. Promo wording.", "lore": None, "promoText": "Promo line."}
    assert build.report["reprintRevisionIgnored"] == [{"wiki": "LOTR-EN00S013.1", "reprintOf": "LOTR-EN01S050.0"}]
    assert not any(b["id"] == "decipher-2002-09-03" for b in build.batches.values())
    assert not any(e["wikiId"] == "LOTR-EN00S013.1" for e in build.report["noImage"])


def reprint_of_axe(wiki, game_text):
    """The fixtures with Wrong Card made a reprint of Axe Strike that reads game_text."""
    axe = next(c for c in wiki["cards"] if c["ID"] == "LOTR-EN01S003.0")
    next(c for c in wiki["cards"] if c["ID"] == "LOTR-EN01A003.0").update(
        Title="Axe Strike", Culture=axe["Culture"], CardType=axe["CardType"], ReprintBaseID="LOTR-EN01S003.0")
    row = next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S003.0")
    wiki["releases"].append({**row, "ID": "LOTR-EN01A003.0", "BaseCardID": "LOTR-EN01A003.0", "GameText": game_text})
    return wiki


def test_a_reprint_is_measured_against_its_original_with_deciphers_errata():
    # Axe Strike was printed with "Old text." and Decipher's erratum made it "Decipher errata text."
    _, records = build_from(reprint_of_axe(wiki_fixture(), "Decipher errata text."))
    assert records[WRONG]["reprintOf"] == AXE and "fields" not in records[WRONG]["revs"][0]
    _, records = build_from(reprint_of_axe(wiki_fixture(), "Old text."))
    assert records[WRONG]["revs"][0]["fields"] == {"gameText": "Old text."}  # a printing from before the erratum
    # The PC's erratum of Legolas ("Archer. Errata.") is no Decipher printing: the promo's "Archer." is no difference
    _, records = build_from(wiki_fixture())
    assert "gameText" not in records[PROMO]["revs"][0]["fields"]


def test_a_reprint_has_its_own_languages():
    wiki = wiki_fixture()
    wiki["releases"].append({**next(r for r in wiki["releases"] if r["ID"] == "LOTR-DE01S050.0"), "ID": "LOTR-DE00S013.0",
                             "BaseCardID": "LOTR-EN00S013.0", "ImageFilename": "", "Lore": "Promo."})
    _, records = build_from(wiki)
    assert records[PROMO]["lang"] == {"DE": {"fields": {"lore": "Promo."}}}
    assert list(records[LEGOLAS]["lang"]) == ["DE", "FR"]


def test_a_reprint_with_no_english_printing_has_an_empty_revision_0():
    wiki = wiki_fixture()
    legolas = next(c for c in wiki["cards"] if c["ID"] == "LOTR-EN01S050.0")
    wiki["cards"].append({**legolas, "ID": "LOTR-DE00T001.0", "ReprintBaseID": "LOTR-EN01S050.0", "SetNum": "0", "CardNum": "1",
                          "Subset": "T", "GEMP_ID": "", "Page": "Data:Legolas, Greenleaf (1TF1)/Data"})
    german = next(r for r in wiki["releases"] if r["ID"] == "LOTR-DE01S050.0")
    wiki["releases"].append({**german, "ID": "LOTR-DE00T001.0", "BaseCardID": "LOTR-DE00T001.0", "ImageFilename": ""})
    wiki["releases"].append({**german, "ID": "LOTR-FR00T001.0", "BaseCardID": "LOTR-DE00T001.0", "LanguageCode": "FR",
                             "ImageFilename": "", "Lore": ""})
    build, records = build_from(wiki)
    card = records["LOTR-DE00T001"]
    assert card["reprintOf"] == LEGOLAS and "gemp_id" not in card and (card["set"], card["number"]) == ("0", 1)
    assert card["revs"] == [{"revision": 0}]  # nothing said of an English printing there isn't
    assert card["lang"] == {"DE": {"fields": {"lore": "Und auch ich"}}, "FR": {}}
    assert records[LEGOLAS]["reprints"] == ["LOTR-DE00T001", PROMO]


def test_a_printing_that_was_never_physical_is_listed_on_its_card():
    build, records = build_from(with_prize_printing(wiki_fixture()))
    assert "HDG-EN30A043" not in records and "reprints" not in records[BILBO]
    assert records[BILBO]["alts"] == [{"id": "HDG-EN30A043", "wiki": "/Bilbo,_Expert_Burglar_(30P43)", "gemp_id": "30_43",
                                      "subset": "A", "collInfo": "30P43", "images": {"1x": "/1X/EN/30/HDG-EN30S043.1_card.jpg"}}]
    assert build.played["30_43"]["wikiId"] == "HDG-EN30S043.0" and not build.report["sharedGempId"]
    for record in records.values():
        assert not any({"wikiId", "gempId", "wikiUrl"} & set(alt) for alt in record.get("alts", []))


def test_two_cards_in_their_own_right_under_one_gemp_id_are_reported():
    wiki = wiki_fixture()
    bilbo = next(c for c in wiki["cards"] if c["ID"] == "HDG-EN30S043.0")
    wiki["cards"].append({**bilbo, "ID": "HDG-EN30E043.0", "ReprintBaseID": "HDG-EN30E043.0", "Subset": "E"})
    build, records = build_from(wiki)
    assert records["HDG-EN30E043"]["gemp_id"] == "30_43" and build.played["30_43"]["wikiId"] == "HDG-EN30S043.0"
    assert build.report["sharedGempId"] == [{"gempId": "30_43", "wiki": "HDG-EN30E043.0", "playedAs": "HDG-EN30S043.0"}]


def test_a_reprint_of_a_reprint_is_a_reprint_of_the_original():
    wiki = wiki_fixture()
    legolas = next(c for c in wiki["cards"] if c["ID"] == "LOTR-EN01S050.0")
    wiki["cards"].append({**legolas, "ID": "LOTR-EN12S001.0", "ReprintBaseID": "LOTR-EN00S013.0", "SetNum": "12", "CardNum": "1",
                          "GEMP_ID": ""})
    build, records = build_from(wiki)
    assert records["LOTR-EN12S001"]["reprintOf"] == LEGOLAS
    assert records[LEGOLAS]["reprints"] == [PROMO, "LOTR-EN12S001"] and "reprints" not in records[PROMO]
    assert build.report["reprintOfReprint"] == [{"wiki": "LOTR-EN12S001.0", "reprintOf": "LOTR-EN00S013.0", "original": "LOTR-EN01S050.0"}]


def test_a_reprint_of_no_card_is_reported_and_kept_as_a_card():
    wiki = wiki_fixture()
    next(c for c in wiki["cards"] if c["ID"] == "LOTR-EN00S013.0")["ReprintBaseID"] = "LOTR-EN09S999.0"
    build, records = build_from(wiki)
    assert "reprintOf" not in records[PROMO] and records[PROMO]["revs"][0]["fields"]["title"] == "Legolas"
    assert build.report["reprintOfUnknown"] == [{"wiki": "LOTR-EN00S013.0", "reprintOf": "LOTR-EN09S999.0"}]
    # Gemp says it is a copy of 1_50 and the wiki no longer does
    assert build.report["reprintMismatch"] == [{"wiki": "LOTR-EN00S013.0", "gempId": "0_13", "gempCopyOf": "1_50",
                                                "gempCard": "LOTR-EN01S050.0", "wikiReprintOf": None}]


def test_reprints_that_point_at_each_other_fail_the_build():
    wiki = wiki_fixture()
    next(c for c in wiki["cards"] if c["ID"] == "LOTR-EN01S050.0")["ReprintBaseID"] = "LOTR-EN00S013.0"
    with pytest.raises(RuntimeError, match="leads back to"):
        build_from(wiki)


def test_a_gemp_copy_with_its_own_picture_is_an_art_card_of_the_card_it_copies(tmp_path):
    mapping_file = tmp_path / "blueprintMapping.txt"
    mapping_file.write_text("# promos\n0_13,1_50\n1_366,1_50,LOTR-EN01S050.1\n1_367,1_50,LOTR-EN01U050.0\n1_368,1_50\n"
                            "1_369,1_99,LOTR-EN01U099.0\n1_370,1_50,LOTR-EN01S003.0\ngl_theOneRing,1_3\n", encoding="utf-8")
    pictures = gemp.load_pictures(mapping_file)
    assert pictures == {"1_366": "LOTR-EN01S050.1", "1_367": "LOTR-EN01U050.0", "1_369": "LOTR-EN01U099.0", "1_370": "LOTR-EN01S003.0"}
    index = cdn.Cdn(json.loads((FIXTURES / "manifest.json").read_text()), CDN, TREE)
    build = assemble.Build(CONFIG, wiki_fixture(), gemp.load_blueprints(FIXTURES / "gemp" / "cards"), gemp.load_mapping(mapping_file),
                           index, {}, {}, pictures=pictures)
    records, _ = build.run()
    # Listed on the card it copies, by the ID its picture is named by; the second of an ID says which it is
    assert records[LEGOLAS]["alts"] == [
        {"id": "LOTR-EN01S050", "revision": 1, "gemp_id": "1_366",
         "images": {"1x": "/1X/EN/01/LOTR-EN01S050.1_card.jpg", "4x": "/4X/EN/01/LOTR-EN01S050.1_card.jpg"}},
        {"id": "LOTR-EN01U050", "gemp_id": "1_367"}]
    assert records[LEGOLAS]["reprints"] == [PROMO] and "LOTR-EN01U050" not in records  # not reprints, not records
    assert {"gempId": "1_367", "wikiId": "LOTR-EN01U050.0", "file": "LOTR-EN01U050.0_card.jpg", "what": "alt"} in build.report["noImage"]
    # No picture of its own, no wiki card for the original, or a picture that is a wiki card's: only the report has it
    assert sorted(build.report["gempCopyWithoutWikiCard"], key=lambda e: e["gempId"]) == [
        {"gempId": "1_368", "copyOf": "1_50", "wiki": "LOTR-EN01S050.0", "title": "Legolas", "picture": None},
        {"gempId": "1_369", "copyOf": "1_99", "wiki": None, "title": "Gemp Only Card", "picture": "LOTR-EN01U099.0"},
        {"gempId": "1_370", "copyOf": "1_50", "wiki": "LOTR-EN01S050.0", "title": "Legolas", "picture": "LOTR-EN01S003.0"}]
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((FIXTURES.parent.parent / "schema" / "card-set.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate({"set": "1", "cards": [records[LEGOLAS]]}, schema)


def test_wiki_is_the_page_the_card_is_stored_under(built):
    build, records, _, _ = built
    assert records[LEGOLAS]["wiki"] == "/Legolas,_Greenleaf_(1R50)"
    assert records[PROMO]["wiki"] == "/Legolas,_Greenleaf_(0P13)"  # a reprint has its own page
    assert records[CACHE]["wiki"] == "/Soldier%27s_Cache_(18U58)"  # written as the wiki writes it
    assert not build.report["oddDataPage"]


def test_wiki_card_stored_off_its_data_page_is_reported():
    wiki = wiki_fixture()
    stored = {"LOTR-EN01S003.0": "Data:Scratch", "LOTR-EN01S050.0": "Legolas, Greenleaf (1R50)/Data"}
    for card in wiki["cards"]:
        card["Page"] = stored.get(card["ID"], card["Page"])
    build, records = build_from(wiki)
    assert "wiki" not in records[AXE]
    # The Data subpage in the main namespace still names the card's page
    assert records[LEGOLAS]["wiki"] == "/Legolas,_Greenleaf_(1R50)"
    assert sorted(build.report["oddDataPage"], key=lambda e: e["wiki"]) == [
        {"wiki": "LOTR-EN01S003.0", "storedOn": "Data:Scratch", "page": None},
        {"wiki": "LOTR-EN01S050.0", "storedOn": "Legolas, Greenleaf (1R50)/Data", "page": "/Legolas,_Greenleaf_(1R50)"},
    ]
    assert "oddDataPage" in dict(report.SECTIONS)


def test_a_wiki_page_is_a_path_that_keeps_the_punctuation_the_wiki_keeps():
    assert assemble.page_path("Forth the Three Hunters! (15C60)") == "/Forth_the_Three_Hunters!_(15C60)"
    assert assemble.page_path("Rath Dinen (V0 1)") == "/Rath_Dinen_(V0_1)"
    assert assemble.page_path("What Are We Waiting For? (1C1)") == "/What_Are_We_Waiting_For%3F_(1C1)"


def test_paths_start_with_a_slash_and_the_tree_says_where_it_is(built):
    _, records, _, _ = built
    index = cdn.Cdn(json.loads((FIXTURES / "manifest.json").read_text()), CDN, TREE)
    assert index.location == "https://cdn.lotrtcgpc.net/wiki"
    assert index.location + records[LEGOLAS]["revs"][0]["images"]["1x"] == "https://cdn.lotrtcgpc.net/wiki/1X/EN/01/LOTR-EN01S050.0_card.jpg"
    paths = [records[LEGOLAS]["wiki"], records[PROMO]["wiki"]]
    for record in records.values():
        for holder in [*record["revs"], *record.get("lang", {}).values(), *record.get("alts", [])]:
            paths += list(holder.get("images", {}).values())
    assert len(paths) > 10 and all(path.startswith("/") and "://" not in path for path in paths)


def test_unique_is_the_number_of_dots(built):
    _, records, _, _ = built
    assert [assemble.dots(v) for v in ("1", "0", True, False, None, 2, "3", 4)] == [1, 4, 1, 4, 4, 2, 3, 4]
    assert assemble.to_value("unique", "1") == 1 and assemble.to_value("unique", "0") == 4
    assert assemble.to_value("unique", "") is None  # blank on a revision row: unchanged
    assert records[LEGOLAS]["revs"][0]["fields"]["unique"] == 1 and records[AXE]["revs"][0]["fields"]["unique"] == 4


def test_the_dots_of_a_two_dot_card_are_gemps_while_the_wiki_says_only_unique():
    blueprints = gemp.load_blueprints(FIXTURES / "gemp" / "cards")
    blueprints["1_50"]["unique"] = blueprints["51_50"]["unique"] = 2
    blueprints["1_3"]["unique"] = 3  # the wiki says this one is not unique: that stands, and the report shows the difference
    wiki = wiki_fixture()
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S050.1")["IsUnique"] = "1"  # the revision row repeats it
    build, records = build_from(wiki, blueprints)
    first, later = records[LEGOLAS]["revs"]
    assert first["fields"]["unique"] == 2 and "unique" not in later["fields"]
    assert build.report["uniqueFromGemp"] == [{"gempId": "1_50", "wiki": "LOTR-EN01S050.0", "unique": 2}]
    # The promo printing's row says "unique" as well: it has its original's dots, which is no difference between them
    assert "unique" not in records[PROMO]["revs"][0]["fields"]
    assert records[AXE]["revs"][0]["fields"]["unique"] == 4
    found = report.compare(build.played, blueprints)
    assert [(e["gempId"], e["gemp"], e["wiki_value"]) for e in found["valueMismatch"] if e["field"] == "unique"] == [("1_3", 3, 4)]
    # A number of dots the wiki gives itself stands, whatever Gemp says
    next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S050.0")["IsUnique"] = "3"
    build, records = build_from(wiki, blueprints)
    assert records[LEGOLAS]["revs"][0]["fields"]["unique"] == 3 and not build.report["uniqueFromGemp"]
    assert "unique" not in records[PROMO]["revs"][0]["fields"]


def test_aka_is_the_cards_nicknames():
    build, records = build_from(wiki_fixture(), aka={LEGOLAS: ["Greenleaf", "Leggy"]})
    assert records[LEGOLAS]["aka"] == ["Greenleaf", "Leggy"]
    assert list(records[LEGOLAS])[:6] == ["id", "gemp_id", "set", "number", "wiki", "aka"]
    assert "aka" not in records[AXE]
    with pytest.raises(RuntimeError, match="LOTR-EN99S999, which is no wiki card"):
        build_from(wiki_fixture(), aka={"LOTR-EN99S999": ["Nobody"]})


def test_every_issuer_the_build_knows_is_in_the_schema_and_any_other_is_reported():
    schema = json.loads((FIXTURES.parent.parent / "schema" / "card-set.schema.json").read_text(encoding="utf-8"))
    assert schema["$defs"]["laterRevision"]["properties"]["issuer"]["enum"] == list(assemble.ISSUERS)
    wiki = wiki_fixture()
    next(r for r in wiki["releases"] if r["ID"] == "HDG-EN30S043.1")["Issuer"] = "Somebody New"
    build, records = build_from(wiki)
    assert build.report["unknownIssuer"] == [{"wiki": "HDG-EN30S043.1", "issuer": "Somebody New"}]
    assert not run()[0].report["unknownIssuer"] and "unknownIssuer" in dict(report.SECTIONS)
    # In a set with no errata blueprints Gemp plays the card with every revision, whoever issued it
    assert records[BILBO]["revs"][1]["issuer"] == "Somebody New" and build.played["30_43"]["gameText"] == "Burglar. Revised."


def test_the_wiki_issuer_name_is_written_short():
    assert assemble.issuer_of({"Issuer": "Player's Council"}) == "PC"
    assert assemble.issuer_of({"Issuer": "Decipher"}) == "Decipher" and assemble.issuer_of({"Issuer": ""}) is None


def test_built_records_match_the_schema(built):
    jsonschema = pytest.importorskip("jsonschema")
    _, records, _, _ = built
    schema = json.loads((FIXTURES.parent.parent / "schema" / "card-set.schema.json").read_text(encoding="utf-8"))
    for set_id in {r["set"] for r in records.values()}:
        jsonschema.validate({"set": set_id, "cards": [r for r in records.values() if r["set"] == set_id]}, schema)
    _, records = build_from(with_prize_printing(wiki_fixture()))  # with an alt
    jsonschema.validate({"set": "30", "cards": [records[BILBO]]}, schema)


def test_hobbit_draft_game_card_is_played_with_its_pc_revision(built):
    build, records, _, _ = built
    bilbo = records[BILBO]
    first, revision = bilbo["revs"]
    assert bilbo["gemp_id"] == "30_43" and first["fields"]["gameText"] == "Burglar."
    # No errata blueprint for set 30 (there is no set 80): the revision has no Gemp ID of its own,
    # and Gemp plays 30_43 with it applied
    assert revision == {"revision": 1, "issuer": "Enola", "fields": {"gameText": "Burglar. Revised."},
                        "images": {"1x": "/1X/EN/30/HDG-EN30S043.1_card.jpg"}}
    assert build.played["30_43"]["gameText"] == "Burglar. Revised."
    assert first["images"] == {"1x": "/1X/EN/30/HDG-EN30S043.0_card.jpg"}
    assert bilbo["wiki"] == "/Bilbo,_Expert_Burglar_(30HDG43)"


def test_two_rows_marked_standard_the_one_named_standard_is_the_card():
    wiki = wiki_fixture()
    bilbo = next(c for c in wiki["cards"] if c["ID"] == "HDG-EN30S043.0")
    # A promo printing whose row says subset S as the card's does (the wiki's Hobbit promos do)
    wiki["cards"].append({**bilbo, "ID": "HDG-EN30F043.0", "Page": "Data:Bilbo, Expert Burglar (30P43P)/Data"})
    _, records = build_from(wiki)
    assert BILBO in records
    assert [a["id"] for a in records[BILBO]["alts"]] == ["HDG-EN30F043"]
    assert assemble.id_subset("LOTR-ENV1S001.0") == "S" and assemble.id_subset("HDG-EN30F043.0") == "F"


def test_sets_say_what_kind_they_are(built):
    _, records, _, _ = built
    sets = assemble.build_sets(wiki_fixture()["sets"], records)
    # The wiki's sets the records are in: no set 17 (Soldier's Cache is the wiki's 18U58), none for the PC errata blueprints
    assert {s["set"]: s["kind"] for s in sets} == {"0": "decipher", "1": "decipher", "18": "decipher", "30": "fan"}
    assert [(s["set"], s["cards"], s["file"]) for s in sets] == [
        ("0", 1, "cards/00.json"), ("1", 4, "cards/01.json"), ("18", 1, "cards/18.json"), ("30", 1, "cards/30.json")]
    v_set = assemble.build_sets([{"ID": "V1", "Name": "Shadow of the Past", "IsOfficial": "0"}], {"x": {"set": "V1"}})[0]
    assert (v_set["set"], v_set["gemp_set"], v_set["kind"], v_set["file"]) == ("V1", "101", "pc", "cards/V01.json")


def test_title_exception_keeps_a_printing_under_another_title():
    rule = {"wiki": "LOTR-EN01A003.0", "gempId": "1_3"}
    wiki = wiki_fixture()
    next(c for c in wiki["cards"] if c["ID"] == "LOTR-EN01A003.0")["ReprintBaseID"] = "LOTR-EN01S003.0"
    build, records = build_from(wiki, overrides={**OVERRIDES, "titles": [rule]})
    assert records[WRONG]["gemp_id"] == "1_3" and records[WRONG]["reprintOf"] == AXE
    assert records[AXE]["reprints"] == [WRONG]
    assert not build.report["wrongGempId"]
    assert {"wiki": "LOTR-EN01A003.0", "gempId": "1_3", "wikiTitle": "Wrong Card", "gempTitle": "Axe Strike"} in build.report["overridesApplied"]


def test_title_exception_for_a_card_without_that_gemp_id_fails_the_build():
    with pytest.raises(RuntimeError, match="LOTR-EN01S050.0 with Gemp ID 1_3 not found"):
        run({**OVERRIDES, "titles": [{"wiki": "LOTR-EN01S050.0", "gempId": "1_3"}]})


def test_wrong_gemp_id_is_reported_not_used(built):
    build, records, _, _ = built
    assert records[AXE]["gemp_id"] == "1_3" and "reprints" not in records[AXE]
    assert any(e["wiki"] == "LOTR-EN01A003.0" for e in build.report["wrongGempId"])
    assert "gemp_id" not in records[WRONG]  # still the wiki's card, with no Gemp ID to its name


def test_gemp_blueprint_without_a_wiki_card_is_reported_and_has_no_record(built):
    build, records, _, _ = built
    assert not any(record.get("gemp_id") == "1_99" for record in records.values()) and "1_99" not in build.played
    assert build.report["gempOnly"] == [{"gempId": "1_99", "title": "Gemp Only Card"}]


def test_the_printed_card_keeps_its_gemp_id_and_the_unprinted_blueprint_is_an_alt(built):
    build, records, _, _ = built
    # The wiki's card names 18_58, which Gemp has as a copy of 17_35: the record is the wiki's card under its own ID
    cache = records[CACHE]
    assert cache["gemp_id"] == "18_58" and cache["set"] == "18" and "reprintOf" not in cache
    # 17_35 is no wiki card: it is listed on the card, under the picture overrides.json names for it
    assert cache["alts"] == [{"id": "LOTR-EN17S035", "gemp_id": "17_35", "images": {"1x": "/1X/EN/17/LOTR-EN17S035.0_card.jpg"}}]
    assert {"gempId": "17_35", "picture": "LOTR-EN17S035.0"} in build.report["overridesApplied"]
    # Gemp plays the card as its blueprint 17_35: that is what the report compares, and no blueprint is left over
    assert build.played["17_35"]["wikiId"] == "LOTR-EN18S058.0" and "18_58" not in build.played
    assert not any(e["gempId"] in ("17_35", "18_58") for e in build.report["gempOnly"])
    assert not build.report["reprintMismatch"] and not build.report["gempCopyWithoutWikiCard"]


def test_without_a_picture_the_unprinted_blueprint_is_only_in_the_report():
    build, records, _, _ = run({})
    assert records[CACHE]["gemp_id"] == "18_58" and "alts" not in records[CACHE]
    assert build.report["gempCopyWithoutWikiCard"] == [
        {"gempId": "17_35", "copyOf": None, "wiki": "LOTR-EN18S058.0", "title": "Soldier's Cache", "picture": None}]
    assert build.played["17_35"]["wikiId"] == "LOTR-EN18S058.0"


def test_a_picture_rule_that_no_longer_applies_fails_the_build():
    with pytest.raises(RuntimeError, match="Gemp has no 99_1"):
        run({"pictures": [{"gempId": "99_1", "picture": "LOTR-EN17S035.0"}]})
    with pytest.raises(RuntimeError, match="a wiki card names 1_50 now"):
        run({"pictures": [{"gempId": "1_50", "picture": "LOTR-EN17S035.0"}]})
    with pytest.raises(RuntimeError, match="is the Gemp ID of no wiki card's"):
        run({"pictures": [{"gempId": "1_99", "picture": "LOTR-EN17S035.0"}]})
    with pytest.raises(RuntimeError, match="must be a picture's ID"):
        run({"pictures": [{"gempId": "17_35", "picture": "LOTR-EN01S050.0"}]})  # a wiki card's own ID
    with pytest.raises(RuntimeError, match="must be a picture's ID"):
        run({"pictures": [{"gempId": "17_35", "picture": "LOTR17035.jpg"}]})
    mapping = {"0_13": "1_50", "18_58": "17_35"}
    index = cdn.Cdn(json.loads((FIXTURES / "manifest.json").read_text()), CDN, TREE)
    with pytest.raises(RuntimeError, match="blueprintMapping.txt names a picture for 17_35 itself now"):
        assemble.Build(CONFIG, wiki_fixture(), gemp.load_blueprints(FIXTURES / "gemp" / "cards"), mapping, index, OVERRIDES, {},
                       pictures={"17_35": "LOTR-EN17S035.0"}).run()


def test_a_gemp_id_override_gives_a_wiki_card_the_id_gemp_has_it_under():
    # The rule that says which Gemp ID a wiki card is, where the wiki says another or none
    build, records, _, _ = run({"gempIds": [{"match": {"title": "Soldier's Cache"}, "gempId": "17_35"}]})
    assert records[CACHE]["gemp_id"] == "17_35" and "alts" not in records[CACHE]
    assert build.report["overridesApplied"] == [{"wiki": "LOTR-EN18S058.0", "wikiGempId": "18_58", "gempId": "17_35"}]
    assert not build.report["gempCopyWithoutWikiCard"]  # 18_58 is the ID the wiki card itself names


def test_override_that_matches_nothing_fails_the_build():
    with pytest.raises(RuntimeError, match="matched 0"):
        run({"gempIds": [{"match": {"title": "No Such Card"}, "gempId": "1_1"}]})


def test_wiki_card_without_gemp_id_is_reported(built):
    build, _, _, _ = built
    assert {"wiki": "LOTR-EN01S900.0", "title": "No Gemp Id"} in build.report["wikiWithoutGempId"]
    assert "sharedGempId" in dict(report.SECTIONS) and "gempCopyWithoutWikiCard" in dict(report.SECTIONS)


def test_report_compares_values(built):
    build, _, _, blueprints = built
    played = copy.deepcopy(build.played)
    assert dict(report.compare(played, blueprints)) == {}
    played["1_50"]["strength"] = 7
    found = report.compare(played, blueprints)
    assert found["valueMismatch"] == [{"gempId": "1_50", "wiki": "LOTR-EN01S050.0", "title": "Legolas, Greenleaf",
                                       "field": "strength", "gemp": 6, "wiki_value": 7}]


def test_report_compares_every_field_both_sources_have(built):
    build, _, _, blueprints = built
    played, blueprints = copy.deepcopy(build.played), copy.deepcopy(blueprints)
    played["1_50"].update(unique=False, canBearRing=False, signet="None")
    blueprints["1_50"].update(canStartWithRing=True, resistance=7, signet="Aragorn", keywords=["Archer", "Ambush 2"])
    played["1_50"]["gameText"] = "Archer. Ambush (2)."
    fields = {e["field"] for e in report.compare(played, blueprints)["valueMismatch"]}
    assert fields == {"unique", "canBearRing", "resistance", "signet"}
    # "None" and blank are the same; keywords match however the wiki spells their number
    played["1_50"].update(unique=True, canBearRing=True, resistance=7, signet="Aragorn")
    assert dict(report.compare(played, blueprints)) == {}
    blueprints["1_50"]["keywords"] = ["Fierce"]
    assert [e["gemp"] for e in report.compare(played, blueprints)["keywordNotOnWiki"]] == ["Fierce"]


def test_report_errata_card_type_is_compared(built):
    build, _, _, blueprints = built
    blueprints = copy.deepcopy(blueprints)
    blueprints["51_50"]["type"] = "Ally"
    assert [e["field"] for e in report.compare(build.played, blueprints)["erratumNotRecordedOnWiki"]] == ["type"]


def test_report_acknowledged_differences_are_set_aside(built):
    build, _, _, blueprints = built
    played = copy.deepcopy(build.played)
    played["1_50"]["strength"] = 7
    found = report.compare(played, blueprints, [{"gempId": "1_50", "field": "strength", "note": "test"}])
    assert "valueMismatch" not in found and found["acknowledged"][0]["field"] == "strength"


def test_report_text_hygiene(built):
    build, _, _, blueprints = built
    played = copy.deepcopy(build.played)
    played["1_50"]["versions"][0]["wikiText"] = "Ring-bound.Frodo is strength +1."
    played["1_3"]["versions"][0]["wikiText"] = "Spell.\\Exert Gandalf."
    assert {e["wiki"] for e in report.compare(played, blueprints)["textHygiene"]} == {"LOTR-EN01S050.0", "LOTR-EN01S003.0"}


def test_a_language_takes_its_game_text_from_the_tagged_field():
    wiki = wiki_fixture()
    german = next(r for r in wiki["releases"] if r["ID"] == "LOTR-DE01S050.0")
    german["TaggedGameText"] = "<keyword>Bogenschütze.</keyword><br>Entferne <symbol>twilight2</symbol> für einen <symbol>urukhai</symbol> Diener."
    _, records = build_from(wiki)
    assert records[LEGOLAS]["lang"]["DE"]["fields"]["gameText"] == "Bogenschütze. Entferne (2) für einen [URUK-HAI] Diener."


def test_english_text_is_tidied_and_stays_gametext():
    wiki = wiki_fixture()
    english = next(r for r in wiki["releases"] if r["ID"] == "LOTR-EN01S050.0")
    english["GameText"] = "Archer.Skirmish:  Spot a [gondor] ally ( to a minimum of 1 )."
    english["TaggedGameText"] = "<keyword>Archer</keyword>. <br>Skirmish: Spot an ally (to a minimum of 1)."
    build, records = build_from(wiki)
    assert records[LEGOLAS]["revs"][0]["fields"]["gameText"] == "Archer. Skirmish: Spot a [GONDOR] ally (to a minimum of 1)."
    assert [e["wiki"] for e in build.report["gameTextFields"]] == ["LOTR-EN01S050.0"]


def test_texts_that_say_the_same():
    assert text.same_words("Plays to your support area. Spot an Elf.", "Spot an Elf.")
    assert text.same_words("Remove (2) to heal Eomer.", "Remove <symbol>twilight2</symbol> to heal Éomer.")
    assert not text.same_words("Wound a minion.", "Wound 2 minions.")


def test_set_file_names():
    assert [assemble.set_file(n) for n in ("0", "1", "19", "30", "V0", "V1", "V12")] == [
        "00.json", "01.json", "19.json", "30.json", "V00.json", "V01.json", "V12.json"]
    assert assemble.set_file("m1") == "m01.json" and assemble.set_file("promo") == "promo.json"
    assert sorted(["V1", "30", "2", "m1", "V0", "19"], key=assemble.set_order) == ["2", "19", "30", "V0", "V1", "m1"]


def test_records_in_a_file_are_the_standard_cards_then_each_other_subset():
    ids = ["LOTR-EN15G060", "LOTR-EN15A003", "LOTR-EN15S061", "LOTR-EN15S060", "LOTR-EN15E060"]
    records = [{"id": card_id, "number": int(card_id[-3:])} for card_id in ids]
    assert [r["id"] for r in sorted(records, key=assemble.record_order)] == [
        "LOTR-EN15S060", "LOTR-EN15S061", "LOTR-EN15A003", "LOTR-EN15E060", "LOTR-EN15G060"]


def test_report_home_sites():
    assert report._homes(["3"]) == report._homes(["3F"]) == ["3"]
    assert report._homes(["2T", "8T"]) == ["2T", "8T"]


def test_revision_changes_card_type_and_removes_values():
    versions = [
        {"revision": 0, "issuer": None, "fields": {"type": "Event", "strengthMod": "+2", "signet": None, "homeSites": ["2T", "8T"]}},
        {"revision": 1, "issuer": "PC", "fields": {"type": "Condition", "strengthMod": None}},
    ]
    current, last = assemble.Build.layer(versions, {"Decipher", "PC"})
    assert current == {"type": "Condition", "strengthMod": None, "signet": None, "homeSites": ["2T", "8T"]}
    assert last["revision"] == 1
    decipher_only, _ = assemble.Build.layer(versions, {"Decipher"})
    assert decipher_only["type"] == "Event" and decipher_only["strengthMod"] == "+2"
    assert assemble.to_value("homeSites", "2T,8T") == ["2T", "8T"]


def test_gemp_revisions_are_part_of_the_card_and_pc_errata_are_not(built):
    versions = [
        {"revision": 0, "issuer": None, "fields": {"gameText": "As printed."}},
        {"revision": 1, "issuer": "Gemp", "fields": {"gameText": "As Gemp plays it."}},
        {"revision": 2, "issuer": "PC", "fields": {"gameText": "PC errata."}},
    ]
    card, last = assemble.Build.layer(versions, assemble.BASE_ISSUERS)
    assert card["gameText"] == "As Gemp plays it." and last["revision"] == 1
    errata, last = assemble.Build.layer(versions, assemble.BASE_ISSUERS | {assemble.ISSUER_PC})
    assert errata["gameText"] == "PC errata." and last["revision"] == 2
    # a Gemp correction is not an errata batch, dated or not
    build = built[0]
    before = dict(build.batches)
    assert build._batch({"Issuer": "Gemp", "ReleaseDate": "2022-11-10"}) is None and build.batches == before


def test_typo_in_title_still_links_the_card():
    assert assemble.same_title("Ruinous Hail", "Ruinous Hall")
    assert not assemble.same_title("Celeborn", "Arod")
