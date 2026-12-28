"""Standalone build and activation of the offline Shopify reference index."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import urllib.request
from contextlib import closing
from pathlib import Path

from assethub_backend.taxonomy import snapshot as s

BASE = f"https://raw.githubusercontent.com/Shopify/product-taxonomy/v{s.RELEASE}/dist/"
SOURCES = {
    "zh-CN/categories.json": "2ea2663cab4c0accc6411fce15518f4f490a696a8dae371fb81d5821d0e579b9",
    "zh-CN/attributes.json": "8125d2be8de68c581dcca85bb1bd77aa10398591f5eb81bceb5e6e07fd69f2bb",
    "en/categories.txt": "152b2fbaf5e203dfe101940bb66d73c9ea1ec1cee8fac12802488bc1e16e35a7",
}
DDL = """
PRAGMA foreign_keys=ON;
CREATE TABLE metadata(version TEXT PRIMARY KEY, categories INTEGER, attributes INTEGER, options INTEGER);
CREATE TABLE category(gid TEXT PRIMARY KEY,parent_gid TEXT REFERENCES category DEFERRABLE INITIALLY DEFERRED,
 level INTEGER,name TEXT,name_en TEXT,path TEXT,path_en TEXT,zh_key TEXT,en_key TEXT,has_children INTEGER);
CREATE INDEX children ON category(parent_gid,gid);
CREATE INDEX chinese ON category(zh_key);
CREATE INDEX english ON category(en_key);
CREATE TABLE ancestry(ancestor TEXT REFERENCES category,descendant TEXT REFERENCES category,
 PRIMARY KEY(ancestor,descendant)) WITHOUT ROWID;
CREATE INDEX chain ON ancestry(descendant,ancestor);
CREATE TABLE attribute(gid TEXT PRIMARY KEY,handle TEXT UNIQUE,name TEXT);
CREATE TABLE extension(attribute TEXT REFERENCES attribute,handle TEXT,name TEXT,
 PRIMARY KEY(attribute,handle));
CREATE TABLE option(gid TEXT PRIMARY KEY,attribute TEXT REFERENCES attribute,handle TEXT UNIQUE,name TEXT);
CREATE INDEX options ON option(attribute,gid);
CREATE TABLE applicability(category TEXT REFERENCES category,gid TEXT REFERENCES attribute,
 handle TEXT,name TEXT,extended INTEGER,enabled INTEGER,PRIMARY KEY(category,gid,handle)) WITHOUT ROWID;
CREATE TABLE field_map(field TEXT,local_value TEXT,attribute TEXT REFERENCES attribute,
 value TEXT REFERENCES option,PRIMARY KEY(field,local_value));
"""


def archive(raw, download):
    raw.mkdir(parents=True, exist_ok=True)
    records = []
    for name, checksum in SOURCES.items():
        path = raw / Path(name).name
        if not path.exists() and download:
            with urllib.request.urlopen(BASE + name, timeout=90) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != checksum:
                raise ValueError(f"download checksum mismatch: {name}")
            path.write_bytes(data)
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != checksum:
                raise ValueError(f"archive checksum mismatch: {name}")
        records.append(dict(url=BASE + name, language=name.split("/")[0],
                            size=path.stat().st_size, sha256=checksum))
    return records


def paths(categories, english):
    if set(categories) != set(english):
        raise ValueError("bilingual category mismatch")
    for gid, category in categories.items():
        chain = []
        node = gid
        while node is not None:
            if node not in categories or node in chain:
                raise ValueError("orphan or cycle")
            chain.append(node)
            node = categories[node]["parent_id"]
        if category["level"] != len(chain)-1:
            raise ValueError("category level mismatch")
        if category["full_name"] != " > ".join(categories[n]["name"] for n in reversed(chain)):
            raise ValueError("Chinese path mismatch")
        if english[gid].split(" > ") != [english[n].split(" > ")[-1] for n in reversed(chain)]:
            raise ValueError("English path mismatch")
        yield from ((ancestor, gid) for ancestor in chain)


def index(db, categories, english, attributes, mapping):
    db.executescript(DDL)
    handles = {gid: {a["handle"], *(x["handle"] for x in a["extended_attributes"])}
               for gid, a in attributes.items()}
    for gid, a in attributes.items():
        db.execute("INSERT INTO attribute VALUES(?,?,?)", (gid, a["handle"], a["name"]))
        db.executemany("INSERT INTO extension VALUES(?,?,?)",
                       ((gid, x["handle"], x["name"]) for x in a["extended_attributes"]))
        db.executemany("INSERT INTO option VALUES(?,?,?,?)",
                       ((v["id"], gid, v["handle"], v["name"]) for v in a["values"]))
    parents = {row["parent_id"] for row in categories.values()}
    active = {h for h, _ in mapping["attributes"].values()}
    for gid, row in categories.items():
        en = english[gid].split(" > ")[-1]
        db.execute("INSERT INTO category VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (gid, row["parent_id"], row["level"], row["name"], en, row["full_name"],
                    english[gid], s.key(row["name"]), s.key(en), gid in parents))
        for attr in row["attributes"]:
            aid, handle = attr["id"], attr["handle"]
            if handle not in handles.get(aid, ()):
                raise ValueError(f"unknown attribute or extension: {aid}/{handle}")
            db.execute("INSERT INTO applicability VALUES(?,?,?,?,?,?)",
                       (gid, aid, handle, attr["name"], attr["extended"], handle in active and not attr["extended"]))
    db.executemany("INSERT INTO ancestry VALUES(?,?)", paths(categories, english))
    for field, (handle, options) in mapping["attributes"].items():
        for label, value in options.items():
            row = db.execute("""SELECT a.gid,v.gid FROM attribute a JOIN option v ON v.attribute=a.gid
                             WHERE a.handle=? AND v.handle=?""", (handle, handle + "__" + value)).fetchone()
            if not row:
                raise ValueError("unknown mapped attribute value")
            db.execute("INSERT INTO field_map VALUES(?,?,?,?)", (field, label, *row))
    counts = len(categories), len(attributes), db.execute("SELECT count(*) FROM option").fetchone()[0]
    db.execute("INSERT INTO metadata VALUES(?,?,?,?)", (s.VERSION, *counts))
    return counts


def unique(rows):
    result = {}
    for row in rows:
        if row["id"] in result:
            raise ValueError("duplicate ID")
        result[row["id"]] = row
    return result


def validate_rules(categories):
    from assethub_backend.taxonomy.resolve import canonical_item
    rules = {}
    for mode in ("direct", "parent", "conditional", "specific", "fallback"):
        for name, codes in s.MAPPING[mode].items():
            if mode != "fallback":
                if s.key(name) in rules:
                    raise ValueError("duplicate normalized rule")
                rules[s.key(name)] = mode
            for code in codes if isinstance(codes, list) else [codes]:
                if s.CATEGORY + code not in categories:
                    raise ValueError(f"unknown mapped category: {code}")
                if mode == "specific" and code not in s.MAPPING["conditional"][canonical_item(name)]:
                    raise ValueError("alias outside reviewed branch")
    for group in s.WARDROBE["categories"].values():
        for name in group:
            if s.key(name) not in rules:
                raise ValueError("unreviewed local item")
    from assethub_backend.taxonomy.normalize import OPTIONS, PRODUCT
    visual = {k: s.MAPPING["attributes"][k][1] for k in s.MAPPING["visual"]}
    for field, (_, options) in s.MAPPING["attributes"].items():
        if field in visual:
            continue
        if field not in PRODUCT or set(options).difference(OPTIONS[PRODUCT[field]]):
            raise ValueError("unknown local option")
    for code, conditions in s.MAPPING["refinements"]:
        if s.CATEGORY + code not in categories or not conditions:
            raise ValueError("invalid refinement target")
        for field, values in conditions.items():
            if field in visual and values and set(values) <= set(visual[field]):
                continue
            if field not in PRODUCT or not values or (field != "cut" and
                    set(values).difference(OPTIONS[PRODUCT[field]])):
                raise ValueError("invalid refinement condition: " + field)


def build(raw, stage, download=False):
    records = archive(raw, download)
    english = {}
    for line in (raw / "categories.txt").read_text(encoding="utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        gid, path = line.split(" : ", 1)
        if gid.strip() in english:
            raise ValueError("duplicate English category")
        english[gid.strip()] = path
    catalog = json.loads((raw / "categories.json").read_bytes())
    attrs = json.loads((raw / "attributes.json").read_bytes())
    if catalog["version"] != s.RELEASE or attrs["version"] != s.RELEASE:
        raise ValueError("release mismatch")
    categories = unique(c for v in catalog["verticals"] for c in v["categories"])
    attributes = unique(attrs["attributes"])
    validate_rules(categories)
    with closing(sqlite3.connect(stage / "index.sqlite")) as db, db:
        counts = index(db, categories, english, attributes, s.MAPPING)
        if s.RELEASE == "2026-08" and counts != (14606, 8240, 74820):
            raise ValueError("unexpected release totals")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("index integrity check failed")
    shutil.copyfile(s.ROOT / "LICENSE-Shopify.txt", stage / "LICENSE-Shopify.txt")
    with (stage / "index.sqlite").open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    manifest = dict(version=s.VERSION, rules=s.RULE_VERSION, mapping=s.MAPPING, wardrobe=s.WARDROBE,
                    records=records, counts=counts, checksum=checksum)
    (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8")


def verify(folder):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    with (folder / "index.sqlite").open("rb") as source:
        if manifest["version"] != folder.name or hashlib.file_digest(source, "sha256").hexdigest() != manifest["checksum"]:
            raise ValueError("snapshot integrity mismatch")
    return manifest


def compare(previous, current):
    """Offline change report. Never infer a successor for a retired category."""
    before, after = verify(previous), verify(current)
    report = {"previous": previous.name, "current": current.name,
              "mapping_changed": before["mapping"] != after["mapping"],
              "wardrobe_changed": before["wardrobe"] != after["wardrobe"]}
    with closing(sqlite3.connect((current / "index.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS old", ((previous / "index.sqlite").as_uri() + "?mode=ro",))
        for table, parent in (("category", "parent_gid"), ("attribute", "handle"), ("option", "attribute")):
            queries = {
                "added": f"SELECT gid FROM main.{table} EXCEPT SELECT gid FROM old.{table}",
                "retired": f"SELECT gid FROM old.{table} EXCEPT SELECT gid FROM main.{table}",
                "renamed": f"SELECT a.gid FROM main.{table} a JOIN old.{table} b USING(gid) WHERE a.name IS NOT b.name",
                "reassigned": f"SELECT a.gid FROM main.{table} a JOIN old.{table} b USING(gid) WHERE a.{parent} IS NOT b.{parent}",
            }
            report[table] = {kind: sorted(row[0] for row in db.execute(sql)) for kind, sql in queries.items()}
    return report


def activate(version):
    if version != s.VERSION:
        raise ValueError("restore the matching rules and wardrobe before activating this snapshot")
    verify(s.HOME / version)
    with s.reader(version):
        pass
    with tempfile.TemporaryDirectory(dir=s.HOME) as directory:
        pointer = Path(directory) / "active"
        pointer.write_text(version, encoding="utf8")
        os.replace(pointer, s.HOME / "active")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--activate", metavar="VERSION")
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--compare", metavar="PREVIOUS")
    args = parser.parse_args()
    if args.activate:
        activate(args.activate)
        return
    if args.compare:
        if Path(args.compare).name != args.compare or args.compare in (".", ".."):
            parser.error("invalid version")
        print(json.dumps(compare(s.HOME / args.compare, s.HOME / s.VERSION), ensure_ascii=False))
        return
    s.HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=s.HOME) as directory:
        stage = Path(directory) / "stage"
        stage.mkdir()
        build(s.HOME / "raw", stage, args.download)
        destination = s.HOME / s.VERSION
        if not destination.exists():
            stage.rename(destination)
        elif (stage / "manifest.json").read_bytes() != (destination / "manifest.json").read_bytes():
            raise ValueError("snapshot version conflict")
    if args.publish:
        activate(s.VERSION)
    print(s.VERSION)


if __name__ == "__main__":
    main()
