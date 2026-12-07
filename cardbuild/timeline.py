"""The format timeline: copied into data/ with the cards, after checking every card and revision it names.

timeline/format-timeline.json is the input: the published form of decipher-map's format timeline (its ru_formats.py
and ru_publish.py write it: the official formats, their micro-formats and what changed at the start of each, with
cards by this data's ids). It is committed here by hand. The build copies it to data/format-timeline.json and lists
in the report any card it names that this build doesn't have, or any revision a card doesn't have, so a published
timeline always matches the card data beside it. Its hash counts as a source: committing a new timeline makes the
next scheduled check rebuild.
"""
import hashlib
import pathlib

SOURCE = pathlib.Path("timeline") / "format-timeline.json"
# The timeline this build reads: cards by wiki ID, each micro-format's `changes` (decipher-map's
# notes/format-timeline-data.md, Layer 6)
SCHEMA = "format-timeline/4"


def file_hash(path):
    """sha256 of the file with CRLF read as LF, so a Windows checkout (core.autocrlf) hashes as CI does."""
    path = pathlib.Path(path)
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() if path.exists() else None


def readable(timeline):
    """Whether the timeline is of the schema this build reads."""
    return timeline.get("schema") == SCHEMA


def check(timeline, records):
    """Report entries for the cards and revisions the timeline names that aren't in the records. A timeline of
    another schema names its cards another way and is not checked: the one entry says so."""
    if not readable(timeline):
        return [{"card": None, "problem": f"the timeline is {timeline.get('schema')}; this build reads {SCHEMA}", "where": "schema"}]
    # Every ID a card can be named by, with the revisions it has: its own, and those of its alternate printings
    revisions = {}
    for record in records.values():
        known = {0} | {rev["revision"] for rev in record.get("revs") or []}
        revisions[record["id"]] = known
        for alt in record.get("alts") or []:
            revisions.setdefault(alt["id"], known)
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
