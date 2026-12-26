"""Aggregate pending point-surface changes between two trusted inventory exports.

Villa 54e1f07, vc_object_store/src/linking/PointCollectionSurface.cpp and
LinkCandidates.cpp. This is a graph diagnostic after a separate refresh.
It neither verifies a recovery nor establishes fit attachment or accuracy.
The detector saves a winner but no list of equal-scoring candidates.
"""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
from uuid import UUID


DETECTOR = "point-collection-surface"
VERSION = 1


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def rows(items):
    result = {}
    require(isinstance(items, list), "expected inventory rows")
    for row in items:
        ident, record = row["uuid"], row["record"]
        require(str(UUID(ident)) == ident and ident not in result, "bad or repeated UUID")
        require(all(row[k] == record[k] for k in ("uuid", "kind"))
                and row["record_sha256"] == digest(record)
                and row["meta_sha256"] == digest(record["meta"]), "inconsistent record")
        result[ident] = row
    return result


def domain(doc):
    pos = doc["position"]
    require(type(doc["schema_version"]) is int and doc["schema_version"] == 1
            and type(pos["commit_sequence"]) is int and pos["commit_sequence"] >= 0
            and all(isinstance(v, str) and v for v in
                    (pos["store"], pos["generation"], doc["namespace"], doc["stage_sha256"])),
            "invalid inventory header")
    # Edge edits can revise both endpoint records without changing the geometry.
    objects = rows(doc["objects"])
    endpoints = {}
    for ident, obj in objects.items():
        if obj["kind"] not in ("point_collection", "surface"):
            continue
        if obj["geometry_revision"]:
            require("points" in obj["arrays"] and (obj["kind"] == "surface"
                    or "point_ids" in obj["arrays"]), "missing geometry arrays")
        endpoints[ident] = (obj["kind"], obj["retired"], obj["geometry_revision"],
                            obj["arrays"], obj["coordinates"], obj["record"].get("name"))
    return objects, (pos["store"], pos["generation"], doc["namespace"],
                     doc["stage_sha256"], digest(endpoints))


def point_id(anchor):
    if not isinstance(anchor, dict):
        return None
    refs = anchor.get("points")
    if not isinstance(refs, list) or len(refs) != 1 or not isinstance(refs[0], dict):
        return None
    index = refs[0].get("index")
    if (refs[0].get("array") == "point_ids" and isinstance(index, list)
            and len(index) == 1 and type(index[0]) is int and 0 <= index[0] < 2**63):
        return index[0]
    return None


def valid_metadata(meta):
    info = meta.get("point_collection_surface")
    ij = info.get("ij") if isinstance(info, dict) else None
    return (meta.get("anchor_index_space") == "point_id"
            and isinstance(ij, list) and len(ij) == 2
            and all(type(v) in (int, float) and math.isfinite(v) for v in ij)
            and info.get("selection") in ("largest_area", "nearest_named_pair"))


def collect(doc, objects):
    pending = defaultdict(list)
    unresolved, competing, uncertain_collections = set(), set(), set()
    unkeyed = excluded = 0
    for row in rows(doc["relationships"]).values():
        if row["kind"] != "point-surface":
            continue
        record = row["record"]
        state, meta = record["approval_state"], record["meta"]
        require(state in ("approved", "pending", "rejected")
                and type(row["applicable"]) is bool, "unknown relationship state")
        detector = meta.get("detector")
        owned = (state == "pending" and isinstance(detector, dict)
                 and detector.get("name") == DETECTOR)
        if not owned:
            excluded += 1
            if state == "rejected" or not row["applicable"]:
                continue
        a, b = record["a"], record["b"]
        require((a, b) == (row["a"], row["b"])
                and {objects[a]["kind"], objects[b]["kind"]} == {"point_collection", "surface"},
                "invalid point-surface endpoints")
        side, pcl, surface = ("a", a, b) if objects[a]["kind"] == "point_collection" else ("b", b, a)
        pid = point_id(record.get(side + "_anchor"))
        if pid is None:
            # Missing identity could hide a competing link or a withheld winner.
            uncertain_collections.add(pcl)
            unkeyed += 1
            continue
        key = pcl, pid
        if not owned:
            competing.add(key)
            continue
        pending[key].append(surface)
        if (type(detector.get("version")) is not int or detector["version"] != VERSION
                or not row["applicable"] or not valid_metadata(meta)
                or any(objects[u]["retired"] or not objects[u]["geometry_revision"]
                       for u in (pcl, surface))):
            unresolved.add(key)
    duplicates = {k for k, links in pending.items() if len(links) > 1}
    stats = dict(pending_keys=len(pending), duplicate_keys=len(duplicates),
                 multiple_surfaces=sum(len(set(pending[k])) > 1 for k in duplicates),
                 unkeyed_edges=unkeyed, excluded_edges=excluded)
    return pending, duplicates | competing, unresolved, uncertain_collections, stats


def compare(before, after):
    """Count keys seen in either pending detector set. Never emit identifiers."""
    old, old_domain = domain(before)
    new, new_domain = domain(after)
    require(old_domain == new_domain, "different store, stage or endpoint geometry")
    require(before["position"]["commit_sequence"] <= after["position"]["commit_sequence"],
            "reversed inventories")
    left, a, u, c, s = collect(before, old)
    right, b, v, d, t = collect(after, new)
    keys = left.keys() | right.keys()
    unresolved = u | v | {k for k in keys if k[0] in c or k[0] in d}
    ambiguous = (keys & (a | b)) - unresolved
    scored = keys - unresolved - ambiguous
    both = scored & left.keys() & right.keys()
    same = sum(left[k] == right[k] for k in both)
    return dict(detector=DETECTOR, version=VERSION, geometric_ties="unobservable",
                observed_keys=len(keys), comparable_keys=len(scored),
                retained_same=same, switched_winners=len(both) - same,
                no_longer_linked=len(scored - right.keys()), newly_linked=len(scored - left.keys()),
                ambiguous_keys=len(ambiguous), unresolved_keys=len(unresolved),
                **{"before_" + k: x for k, x in s.items()},
                **{"after_" + k: x for k, x in t.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before_refresh", type=Path)
    parser.add_argument("after_refresh", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != ".csv" or args.output.is_symlink():
        parser.error("use a new CSV path")
    try:
        report = compare(*(json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=unique)
                           for p in (args.before_refresh, args.after_refresh)))
        with args.output.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(report))
            writer.writeheader()
            writer.writerow(report)
    except FileExistsError:
        parser.error("choose a new CSV destination")
    except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError, RecursionError):
        parser.error("cannot compare these inventories or write the report")
    print("Pending detector winners only. Geometric ties and fit use are unobservable.", file=sys.stderr)
    if any(report[k] for k in ("ambiguous_keys", "unresolved_keys",
                              "before_unkeyed_edges", "after_unkeyed_edges")):
        print("Warning: ambiguous or unresolved contacts excluded. Review privately.", file=sys.stderr)


if __name__ == "__main__":
    main()
