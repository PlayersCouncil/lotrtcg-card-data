"""The format timeline: published beside the cards, and checked against them by every build.

data/format-timeline.json is the published form of decipher-map's format timeline (its ru_formats.py and
ru_publish.py write it there: the official formats, their micro-formats and what changed at the start of each, with
cards by this data's ids). It is the one file in data/ the build doesn't write: it is committed by hand. The build
reads it and lists in the report any card it names that this build doesn't have, or any revision a card doesn't
have, so the report says whether the timeline matches the card data beside it. Its hash counts as a source:
committing a new timeline makes the next scheduled check rebuild.
"""
import hashlib
import pathlib

SOURCE = pathlib.Path("data") / "format-timeline.json"
# The timeline this build checks: cards by wiki ID, each micro-format's `changes` (decipher-map's
# notes/format-timeline-data.md, Layer 6)
SCHEMA = "format-timeline/4"


def file_hash(path):
    """sha256 of the file with CRLF read as LF, so a Windows checkout (core.autocrlf) hashes as CI does."""
    path = pathlib.Path(path)
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() if path.exists() else None


def readable(timeline):
    """Whether the timeline is of the schema this build checks."""
    return timeline.get("schema") == SCHEMA


def check(timeline, records):
    """Report entries for the cards and revisions the timeline names that aren't in the records. A timeline of
    another schema names its cards another way and can't be checked: the one entry says so."""
    if not readable(timeline):
        return [{"card": None, "problem": f"the timeline is {timeline.get('schema')}; this build checks {SCHEMA}", "where": "schema"}]
    # Every ID a card can be named by, with the revisions it has. A printing of another card (a record with
    # reprintOf, or one of a card's alts) has its original's revisions beside any of its own.
    revisions = {record["id"]: {rev["revision"] for rev in record.get("revs") or []} for record in records.values()}
    for record in records.values():
        for alt in record.get("alts") or []:
            if "id" in alt:  # one without is the card itself under another Gemp ID
                revisions.setdefault(alt["id"], revisions[record["id"]])
    for record in records.values():
        if record.get("reprintOf"):
            revisions[record["id"]] = revisions[record["id"]] | revisions.get(record["reprintOf"], set())
    problems, seen = [], set()

    def card(cid, where, revision=None):
        if cid not in revisions:
            problem = "no such card"
        elif revision is not None and revision not in revisions[cid]:
            problem = f"no revision {revision}"
        else:
            return
        if (cid, problem) not in seen:
            seen.add((cid, problem))
            problems.append({"card": cid, "problem": problem, "where": where})

    for e in timeline.get("events", []):
        for c in e.get("cards") or []:
            if isinstance(c, str):
                card(c, e["id"])
            else:
                card(c["card"], e["id"], c.get("revision") if e["kind"] in ("errata", "pc-errata") else None)
                if c.get("printing"):
                    card(c["printing"], e["id"])
        for c in e.get("changes") or []:
            if c.get("card"):
                card(c["card"], e["id"])
    for m in timeline.get("microformats", []):
        where = m.get("key") or m.get("id")
        changes = m.get("changes") or {}
        for moved in (changes.get("errata") or {}).values():
            for x in moved.get("add") or []:
                card(x["card"], where, x["revision"])
            for cid in moved.get("remove") or []:
                card(cid, where)
        for moved in [*(changes.get("lists") or {}).values(), changes.get("extraCards") or {}]:
            for cid in [*(moved.get("add") or []), *(moved.get("remove") or [])]:
                card(cid, where)
    return problems
