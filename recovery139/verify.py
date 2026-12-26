"""Verify a PHerc. 139 additive surface import from trusted pre-refresh inventories.

Read only the three supplied JSON files. Use trusted inventory exports captured
from closed snapshots of the same local store. No database or source paths in
a record are followed. The comparison covers current exported heads and the
designated reserved IDs, not arbitrary history, detector refresh or other stores.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import struct
import uuid

VOLUME = "20250728140407"
# SHA-256 of canonical JSON for the 37 sorted names in source/mesh_sources139.json.
FOLDERS = "a2d017b49d8da7c3b020ee53aee51349905ad0f76bba013558b007a361925ede"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      allow_nan=False, separators=(",", ":")).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value),
            "invalid SHA-256")
    return value


def identifier(value):
    require(isinstance(value, str), "invalid UUID")
    parsed = uuid.UUID(value)
    require(str(parsed) == value and parsed.variant == uuid.RFC_4122,
            "expected canonical RFC UUID")
    return value


def decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(pairs) == len(obj), "duplicate JSON key")
        return obj
    result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    canonical(result)  # also reject non-finite numbers, including exponent overflow
    require(isinstance(result, dict) and type(result.get("schema_version")) is int
            and result["schema_version"] == 1, "expected schema version 1")
    return result


def check_reference(ref, position, key, ident):
    require(ref["store"] == position["store"] and ref["generation"] == position["generation"]
            and ref[key] == ident and type(ref["version"]) is int and ref["version"] > 0,
            "inconsistent pinned reference")


def frame(value):
    require(isinstance(value, dict) and value.get("volume_uuid") == VOLUME
            and type(value.get("scale_factor")) in (int, float)
            and value["scale_factor"] == 1, "unexpected surface coordinate frame")


def surface(row):
    require(row["retired"] is False and row["geometry_revision"], "unusable surface")
    frame(row["coordinates"])
    sig = row["signature"]
    shape, scale = sig["shape_yx"], sig["scale"]
    require(isinstance(shape, list) and len(shape) == 2 and
            all(type(x) is int and x > 0 for x in shape), "bad surface shape")
    require(isinstance(scale, list) and len(scale) == 2 and
            all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in scale),
            "bad surface scale")
    digest(sig["geometry_sha256"])
    digest(sig["ordered_xyz_sha256"])
    details = row["record"]["surface"]
    require([details["grid_height"], details["grid_width"]] == shape,
            "native surface dimensions mismatch")
    for values in (details["scale"], row["geometry_attributes"]["scale"]):
        require(isinstance(values, list) and len(values) == 2
                and all(type(v) in (int, float) for v in values)
                and struct.pack("<2f", *values) == struct.pack("<2f", *scale),
                "native surface scale mismatch")
    require(row["record"].get("storage_kind") == "sqlite"
            and row["record"].get("storage_ref") == row["geometry_revision"],
            "inconsistent native geometry revision")
    arrays = row["arrays"]
    channels = sig["channels"]
    require(isinstance(channels, dict) and "points" not in channels
            and set(arrays) == {"points", *channels}, "incomplete channel inventory")
    require(arrays["points"]["shape"] == [*shape, 3], "XYZ shape mismatch")
    points = arrays["points"]
    require(points["dtype"] == "<f4" and points["byte_length"] == math.prod(shape)*12
            and points["sha256"] == sig["ordered_xyz_sha256"], "XYZ payload mismatch")
    require(canonical(row["coordinates"]) == canonical(row["record"]["meta"]["coordinates"]),
            "inconsistent coordinate metadata")
    source = row["record"]["meta"].get("source", {})
    require(canonical(source) == canonical(row["source"]), "inconsistent source metadata")
    for key, channel in channels.items():
        expected = {k: arrays[key][k] for k in ("shape", "dtype", "sha256")}
        require(canonical(channel) == canonical(expected), "channel signature mismatch")
    return sig


def inventory(doc):
    digest(doc["snapshot_sha256"])
    digest(doc["stage_sha256"])
    position = doc["position"]
    require(isinstance(position["store"], str) and position["store"]
            and type(position["generation"]) in (int, str) and bool(position["generation"])
            and type(position["commit_sequence"]) is int and position["commit_sequence"] >= 0,
            "invalid store position")
    objects, edges = {}, {}
    for key, bucket, flag in (("objects", objects, "object"),
                              ("relationships", edges, "relationship")):
        require(isinstance(doc[key], list), "invalid inventory")
        for row in doc[key]:
            ident = identifier(row["uuid"])
            require(ident not in bucket, f"duplicate {flag} UUID")
            record = row["record"]
            require(record["uuid"] == ident and record["kind"] == row["kind"]
                    and row["record_sha256"] == sha(canonical(record))
                    and row["meta_sha256"] == sha(canonical(record["meta"])),
                    f"invalid {flag} record or metadata digest")
            check_reference(row["reference"], position, flag, ident)
            if "version" in record:
                require(record["version"] == row["reference"]["version"],
                        "native revision number mismatch")
            if flag == "object":
                require(type(row["retired"]) is bool and isinstance(row["arrays"], dict)
                        and row["retired"] == record["retired"], "inconsistent object state")
                for arr in row["arrays"].values():
                    digest(arr["sha256"])
                    require(isinstance(arr["shape"], list) and isinstance(arr["dtype"], str)
                            and type(arr["byte_length"]) is int and arr["byte_length"] >= 0,
                            "invalid geometry array descriptor")
                if row["kind"] == "point_collection":
                    require(row["geometry_revision"] and {"points", "point_ids"} <= set(row["arrays"]),
                            "point payload not represented in inventory")
                if row["kind"] == "surface":
                    surface(row)
            else:
                for side in ("a", "b"):
                    endpoint = row[side]
                    require(endpoint in objects and endpoint == record[side]
                            and not objects[endpoint]["retired"],
                            "missing or mismatched relationship endpoint")
                    check_reference(row[side+"_reference"], position, "object", endpoint)
            bucket[ident] = row
    require(not set(edges).intersection(objects), "edge and object identities collide")
    return objects, edges


def index_plan(plan):
    namespace = uuid.UUID(identifier(plan["namespace"]))
    legacy = str(uuid.uuid5(namespace, "patch:output_tifxyz"))
    require(plan["volume"] == VOLUME, "wrong target volume")
    retain, add = {}, {}
    names = []
    reserved = {legacy}
    for label, bucket in (("retained", retain), ("additions", add)):
        require(isinstance(plan[label], list), "expected a list of planned surfaces")
        for row in plan[label]:
            name = row["folder"]
            derived = str(uuid.uuid5(namespace, "patch:" + name))
            ident = identifier(row["uuid"])
            require(ident not in retain and ident not in add, "duplicate planned UUID")
            if label == "retained":
                require(row["staged_uuid"] == derived and ident in (derived, legacy),
                        "wrong retained surface identity")
            else:
                require(ident == derived, "wrong added surface identity")
                frame(row["coordinates"])
            names.append(name)
            reserved.add(derived)
            bucket[ident] = row
    require(len(names) == 37 and sha(canonical(sorted(names))) == FOLDERS and len(reserved) == 38,
            "expected the complete 37-folder reference pack")
    return retain, add, reserved, legacy


def reservations(doc, objects, keys):
    index = doc["reserved"]
    require(isinstance(index, dict) and set(index) == keys,
            "expected every staged and legacy reservation")
    for ident, revision in index.items():
        if ident not in objects:
            require(revision is None, "reserved UUID lacks a visible object")
        else:
            require(objects[ident]["kind"] == "surface" and isinstance(revision, dict)
                    and revision["object_uuid"] == ident and revision["deleted"] is False,
                    "unexpected reservation or tombstone")
            obj = objects[ident]
            require(all(revision[key] == obj["reference"][key] for key in ("store", "generation", "version"))
                    and revision["geometry_revision"] == obj["geometry_revision"],
                    "reserved version or geometry differs from the visible head")


def verify(before_raw, after_raw, plan_raw, plan_sha256=None):
    """Verify only immutable bytes. The trusted plan is bound to the pre-import inventory."""
    if plan_sha256 is not None:
        require(digest(plan_sha256) == sha(plan_raw), "plan digest mismatch")
    plan = decode(plan_raw)
    require(plan["before_sha256"] == sha(before_raw), "wrong pre-import inventory bytes")
    before, after = decode(before_raw), decode(after_raw)
    require(plan["snapshot_sha256"] == before["snapshot_sha256"], "wrong pre-import snapshot")
    require(before["namespace"] == after["namespace"] == plan["namespace"],
            "namespace mismatch")
    require(before["stage_sha256"] == after["stage_sha256"], "staged source changed")
    require(plan["stage_sha256"] == before["stage_sha256"], "wrong staged source")
    require(canonical(plan["position"]) == canonical(before["position"]), "plan position mismatch")
    old, old_edges = inventory(before)
    new, new_edges = inventory(after)
    p, q = before["position"], after["position"]
    require((p["store"], p["generation"]) == (q["store"], q["generation"]),
            "unrelated stores or generations")
    retain, add, keys, legacy = index_plan(plan)
    advance = q["commit_sequence"] - p["commit_sequence"]
    if add:
        require(advance > 0 and before["snapshot_sha256"] != after["snapshot_sha256"],
                "import did not advance the snapshot")
    else:
        require(advance == 0 and before["snapshot_sha256"] == after["snapshot_sha256"],
                "expected the identical snapshot for an already complete import")
    require({k for k,v in old.items() if v["kind"] == "surface"} == set(retain),
            "retained surface set does not match the original inventory")
    require(set(new) == set(old) | set(add) and not set(old).intersection(add),
            "missing, extra or previously occupied object IDs")
    reservations(before, old, keys)
    reservations(after, new, keys)
    for ident in keys - set(add):
        require(canonical(before["reserved"][ident]) == canonical(after["reserved"][ident]),
                "existing reservation changed")
    for ident, row in old.items():
        require(canonical(row) == canonical(new[ident]), "existing object changed")
    require(set(old_edges) == set(new_edges), "relationships added or removed")
    for ident, row in old_edges.items():
        require(canonical(row) == canonical(new_edges[ident]), "existing relationship changed")
    seen = set()
    for ident, expected in {**retain, **add}.items():
        actual = new[ident]
        sig = surface(actual)
        require(actual["record"]["name"] == Path(expected["folder"]).stem,
                "surface name does not identify the planned input")
        if ident == legacy:
            require(actual["source"].get("uuid_derivation") == {
                    "namespace": plan["namespace"], "name": "patch:output_tifxyz"},
                    "legacy identity lacks the expected native derivation")
        else:
            require("uuid_derivation" not in actual["source"], "unexpected UUID derivation")
        require(sig["geometry_sha256"] not in seen, "duplicate surface geometry")
        seen.add(sig["geometry_sha256"])
        if ident in add:
            require(canonical(sig) == canonical(expected["signature"]),
                    "added surface geometry, scale or channels differ")
    return dict(status="verified", previous_objects=len(old), retained_surfaces=len(retain),
                legacy_retained=legacy in retain, added_surfaces=len(add), total_surfaces=len(seen),
                preserved_point_collections=sum(r["kind"] == "point_collection" for r in old.values()),
                preserved_mark_arrays=sum("mark" in r["arrays"] for r in old.values()),
                preserved_relationships=len(old_edges),
                preserved_point_surface_links=sum(r["kind"] == "point-surface" for r in old_edges.values()),
                plan_sha256=sha(plan_raw), after_sha256=sha(after_raw))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("before", "after", "plan"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--plan-sha256", help="trusted SHA-256 recorded before importing")
    args = parser.parse_args(argv)
    try:
        result = verify(args.before.read_bytes(), args.after.read_bytes(), args.plan.read_bytes(),
                        args.plan_sha256)
    except (OSError, KeyError, TypeError, AttributeError, IndexError, OverflowError, ValueError, struct.error,
            RecursionError) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
