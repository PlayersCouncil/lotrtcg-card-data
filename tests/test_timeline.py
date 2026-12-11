"""The format timeline check (cardbuild.timeline): every card and revision it names must be in the build."""
from cardbuild import timeline

RECORDS = {
    "LOTR-EN01S040": {"id": "LOTR-EN01S040", "revs": [{"revision": 0}, {"revision": 1}], "alts": [{"id": "LOTR-EN00S099"}, {"gemp_id": "1_400"}]},
    "LOTR-EN01S055": {"id": "LOTR-EN01S055", "revs": [{"revision": 0}, {"revision": 1}, {"revision": 2}]},
    "LOTR-EN01S003": {"id": "LOTR-EN01S003", "revs": [{"revision": 0}]},
    # A reprint of 1S55: a record of its own, with its original's revisions
    "LOTR-EN00S098": {"id": "LOTR-EN00S098", "reprintOf": "LOTR-EN01S055", "revs": [{"revision": 0}]},
}


def test_a_timeline_matching_the_build_has_no_problems():
    tl = {"schema": timeline.SCHEMA,
          "events": [{"id": "pc-errata-2021-03-28", "kind": "pc-errata", "cards": [{"card": "LOTR-EN01S040", "revision": 1}]},
                     {"id": "list-x", "kind": "list", "cards": ["LOTR-EN01S055", "LOTR-EN00S099"], "changes": [{"card": "LOTR-EN01S055"}]},
                     {"id": "card-x", "kind": "card", "cards": [{"card": "LOTR-EN01S040", "printing": "LOTR-EN00S099"}]}],
          "microformats": [{"key": "pc_movie@2021-03-28", "changes": {
              "errata": {"decipher": {"add": [{"card": "LOTR-EN01S055", "revision": 2}], "remove": ["LOTR-EN01S003"]},
                         "pc": {"add": [{"card": "LOTR-EN01S040", "revision": 1}]}},
              "lists": {"pc xlist": {"add": ["LOTR-EN01S040"], "remove": ["LOTR-EN01S055"]}},
              "extraCards": {"add": ["LOTR-EN00S099"]}}},
              {"key": "pc_movie@2021-05-07", "changes": {}}]}
    assert timeline.check(tl, RECORDS) == []


def test_unknown_cards_and_revisions_are_reported_once():
    tl = {"schema": timeline.SCHEMA,
          "events": [{"id": "errata-2002-09-03", "kind": "errata", "cards": [{"card": "LOTR-EN01S040", "revision": 3},
                                                                             {"card": "LOTR-EN09S999", "revision": 1}]}],
          "microformats": [{"key": "open@2002-11-13", "changes": {
              "errata": {"decipher": {"add": [{"card": "LOTR-EN01S040", "revision": 3}]}},
              "lists": {"x": {"remove": ["1_40"]}}, "extraCards": {"add": ["LOTR-EN09S999"]}}}]}
    problems = timeline.check(tl, RECORDS)
    assert {(p["card"], p["problem"]) for p in problems} == {
        ("LOTR-EN01S040", "no revision 3"), ("LOTR-EN09S999", "no such card"), ("1_40", "no such card")}
    assert len(problems) == 3


def test_a_timeline_of_another_schema_is_not_read():
    tl = {"schema": "format-timeline/3", "events": [], "microformats": [{"key": "open@2002-11-13", "errata": {"decipher": [{"card": "9_999", "revision": 1}]}}]}
    assert not timeline.readable(tl)
    (problem,) = timeline.check(tl, RECORDS)
    assert problem["where"] == "schema" and "format-timeline/3" in problem["problem"]


def test_a_reprint_is_a_card_with_its_originals_revisions():
    tl = {"schema": timeline.SCHEMA,
          "events": [{"id": "errata-x", "kind": "errata", "cards": [{"card": "LOTR-EN00S098", "revision": 2},
                                                                     {"card": "LOTR-EN00S098", "revision": 3}]}],
          "microformats": [{"key": "open@2002-11-13", "changes": {"extraCards": {"add": ["LOTR-EN00S098"]}}}]}
    assert [(p["card"], p["problem"]) for p in timeline.check(tl, RECORDS)] == [("LOTR-EN00S098", "no revision 3")]
