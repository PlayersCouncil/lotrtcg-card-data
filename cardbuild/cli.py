"""Command line: `check` (have the sources changed?) and `build` (rebuild the dataset).

    python -m cardbuild check [--force] [--github-output FILE]
    python -m cardbuild build --gemp PATH [--wiki-cache DIR] [--manifest FILE]
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import sys

from . import assemble, cdn, gemp, report, timeline, wiki

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SCHEMA_VERSION = 4


def load_json(path, default=None):
    path = pathlib.Path(path)
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def dump(path, data):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return text


def load_aka(path):
    """aka.json's nicknames: {card ID: [nickname, ...]}. Anything else in the file's `aka` fails the build."""
    aka = load_json(path, {}).get("aka", {})
    for card_id, names in aka.items():
        if not isinstance(names, list) or not names or not all(isinstance(name, str) and name.strip() for name in names):
            raise RuntimeError(f"aka.json: {card_id} needs a list of nicknames, got {names!r}")
    return aka


def current_sources(config, wiki_client, manifest=None, gemp_sha=None):
    token = os.environ.get("GITHUB_TOKEN")
    if gemp_sha:
        # Offline: the caller knows which Gemp commit it checked out
        commits = {path: gemp_sha for path in config["gemp"]["watchPaths"]}
    else:
        commits = {path: gemp.latest_commit(config["gemp"]["repo"], config["gemp"]["branch"], path, token)
                   for path in config["gemp"]["watchPaths"]}
    if manifest is None:
        manifest = cdn.fetch_manifest(config["cdn"]["manifest"], config["wiki"]["userAgent"])
    return {
        "wiki": wiki_client.latest_revision(config["wiki"]["watchNamespaces"]),
        "gemp": {"repo": config["gemp"]["repo"], "branch": config["gemp"]["branch"], "commits": commits},
        "cdn": {"manifestHash": manifest.get("hash")},
        "timeline": {"sha256": timeline.file_hash(ROOT / timeline.SOURCE)},
        "aka": {"sha256": timeline.file_hash(ROOT / "aka.json")},
    }, manifest


def sources_key(sources):
    return {
        "wiki": sources["wiki"]["revid"],
        "gemp": [sources["gemp"]["repo"], sources["gemp"]["branch"], sorted(sources["gemp"]["commits"].items())],
        "cdn": sources["cdn"]["manifestHash"],
        "timeline": (sources.get("timeline") or {}).get("sha256"),
        "aka": (sources.get("aka") or {}).get("sha256"),
    }


def make_wiki(config):
    return wiki.Wiki(config["wiki"]["api"], config["wiki"]["delaySeconds"], config["wiki"]["userAgent"])


def cmd_check(args):
    config = load_json(ROOT / "config.json")
    sources, _ = current_sources(config, make_wiki(config), gemp_sha=args.gemp_sha)
    previous = load_json(DATA / "version.json", {})
    changed = (args.force or "sources" not in previous or previous.get("schemaVersion") != SCHEMA_VERSION
               or sources_key(previous["sources"]) != sources_key(sources))
    print(json.dumps({"changed": changed, "sources": sources}, indent=1))
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            handle.write(f"changed={'true' if changed else 'false'}\n")
            handle.write(f"wiki_cache={wiki.cache_name(sources['wiki']['revid'])}\n")
    return 0


def cmd_build(args):
    config = load_json(ROOT / "config.json")
    wiki_client = make_wiki(config)
    manifest = load_json(args.manifest) if args.manifest else None
    sources, manifest = current_sources(config, wiki_client, manifest, gemp_sha=args.gemp_sha)
    cdn_index = cdn.Cdn(manifest, config["cdn"]["base"], config["cdn"]["tree"])
    if not cdn_index.by_size["1x"]:
        # Without the tree every card would come out with no image; better no build than that
        print(f"the CDN file index has no files under {cdn_index.folders['1x']}: not building", file=sys.stderr)
        return 1

    # The wiki pull is the slow part; reuse it when the wiki hasn't changed (the workflow caches this folder)
    cache_file = pathlib.Path(args.wiki_cache) / (wiki.cache_name(sources["wiki"]["revid"]) + ".json") if args.wiki_cache else None
    pulled = load_json(cache_file) if cache_file else None
    if pulled is None:
        print("pulling the wiki (paced, a few minutes)...", file=sys.stderr)
        pulled = wiki_client.pull()
        if cache_file:
            dump(cache_file, pulled)

    gemp_root = pathlib.Path(args.gemp)
    blueprints = gemp.load_blueprints(gemp_root / config["gemp"]["cardsDir"])
    mapping = gemp.load_mapping(gemp_root / config["gemp"]["mappingFile"])
    pictures = gemp.load_pictures(gemp_root / config["gemp"]["mappingFile"])

    build = assemble.Build(config, pulled, blueprints, mapping, cdn_index,
                           load_json(ROOT / "overrides.json", {}), load_json(ROOT / "errata-batches.json", {}).get("names", {}),
                           load_aka(ROOT / "aka.json"), pictures)
    records, batches = build.run()
    build.report["akaWithoutRecord"] = [{"wiki": card_id} for card_id in sorted(build.aka) if card_id not in records]
    overrides = load_json(ROOT / "overrides.json", {})
    build.report.update(report.compare(build.played, blueprints, overrides.get("acknowledged", [])))
    # The format timeline is in data/ already, committed there: the build checks it and leaves it as it is
    timeline_file = ROOT / timeline.SOURCE
    format_timeline = load_json(timeline_file)
    if format_timeline is not None:
        build.report["timeline"] = timeline.check(format_timeline, records)
    final_report = report.finish(build.report)

    # Write the data, then work out whether it changed
    out = pathlib.Path(args.out) if args.out else DATA
    texts = []
    by_set = {}
    for record in records.values():
        by_set.setdefault(record["set"], []).append(record)
    existing = {p.name for p in (out / "cards").glob("*.json")} if (out / "cards").exists() else set()
    written = set()
    for set_id in sorted(by_set, key=assemble.set_order):
        name = assemble.set_file(set_id)
        texts.append(dump(out / "cards" / name, {"set": set_id, "cards": sorted(by_set[set_id], key=assemble.record_order)}))
        written.add(name)
    for stale in existing - written:
        (out / "cards" / stale).unlink()
    texts.append(dump(out / "sets.json", assemble.build_sets(pulled["sets"], records)))
    texts.append(dump(out / "errata-batches.json", batches))
    texts.append(dump(out / "report.json", final_report))
    texts.append(dump(out / "locations.json", {"wiki": config["wiki"]["pages"].rstrip("/"), "images": cdn_index.location}))
    if format_timeline is not None:
        texts.append(timeline_file.read_text(encoding="utf-8"))
        if out.resolve() != timeline_file.parent.resolve():
            # A build written elsewhere (--out) gets the timeline beside it, so the folder is the whole data
            (out / timeline_file.name).write_bytes(timeline_file.read_bytes())
    content_hash = hashlib.sha256("".join(texts).encode("utf-8")).hexdigest()

    previous = load_json(out / "version.json", {})
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    version = {
        "schemaVersion": SCHEMA_VERSION,
        "contentHash": content_hash,
        "builtAt": previous.get("builtAt") if previous.get("contentHash") == content_hash else now,
        "sources": sources,
        # reprints: the cards that are a printing of another (those with reprintOf). errata: the revisions a PC
        # errata blueprint of Gemp's plays (those with a gemp_id of their own)
        "counts": {"cards": len(records),
                   "reprints": sum(1 for r in records.values() if "reprintOf" in r),
                   "errata": sum(1 for r in records.values() for rev in r.get("revs", []) if "gemp_id" in rev),
                   "sets": len(by_set), "errataBatches": len(batches)},
    }
    if format_timeline is not None:
        version["timeline"] = {"schema": format_timeline.get("schema"), "generatedAt": format_timeline.get("generatedAt"),
                               "microformats": len(format_timeline.get("microformats", []))}
    dump(out / "version.json", version)
    (out / "report.md").write_text(report.markdown(final_report, version), encoding="utf-8")
    print(json.dumps({"contentChanged": previous.get("contentHash") != content_hash, **version["counts"],
                      "report": final_report["counts"]}, indent=1))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cardbuild")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="compare the sources with data/version.json")
    check.add_argument("--force", action="store_true")
    check.add_argument("--github-output")
    check.add_argument("--gemp-sha", help="use this Gemp commit instead of asking GitHub")
    build = sub.add_parser("build", help="rebuild data/")
    build.add_argument("--gemp", required=True, help="path to a Gemp checkout")
    build.add_argument("--wiki-cache", help="folder to keep the raw wiki pull in, keyed by wiki revision and by the fields asked for")
    build.add_argument("--manifest", help="use this CDN manifest file instead of fetching it")
    build.add_argument("--out", help="output folder (default: data/)")
    build.add_argument("--gemp-sha", help="the Gemp commit checked out at --gemp, instead of asking GitHub")
    args = parser.parse_args(argv)
    return {"check": cmd_check, "build": cmd_build}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
