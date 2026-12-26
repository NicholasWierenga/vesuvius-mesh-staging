"""Read current contacts from the standalone PHerc. 139 schema-22 fixture only.

The caller supplies a sealed, immutable read-only connection with sqlite3.Row.
No SQL updates or native components. Reject unsupported graphs rather than
reconstructing general Villa relationship applicability. This module does not
open a database. Keep inventories private, including their SQL row evidence.
"""
from collections import defaultdict
import hashlib
import json
import math
from uuid import UUID


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _id(value):
    _check(isinstance(value, bytes) and len(value) == 16, "expected binary schema-22 UUID")
    return str(UUID(bytes=value))


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("utf8")


def _hash(obj):
    return hashlib.sha256(_canonical(obj)).hexdigest()


def _json(raw):
    def pairs(items):
        obj = dict(items)
        _check(len(obj) == len(items), "duplicate JSON field in relationship")
        return obj
    _check(type(raw) is str, "expected text relationship data")
    doc = json.loads(raw, object_pairs_hook=pairs)
    _check(isinstance(doc, dict), "expected a relationship JSON object")
    _canonical(doc)
    return doc


def _evidence(item):
    # Keep every typed SQL column. In particular, SQL NULL differs from an
    # empty string or blob. Metadata and dependency JSON remain verbatim.
    def encode(value):
        if type(value) is bytes:
            return {"blob_hex": value.hex()}
        if type(value) is float:
            _check(math.isfinite(value), "nonfinite SQL real")
            return {"real_hex": value.hex()}
        _check(value is None or type(value) in (int, str), "unexpected SQL value")
        return value
    return {k: encode(item[k]) for k in item.keys()}


def _one(con, query, args=()):
    rows = con.execute(query, args).fetchmany(2)
    _check(len(rows) == 1, "missing or ambiguous relationship pin")
    return rows[0]


def _anchor(edge, side):
    _check(all(edge[side+"_dir_"+axis] is None for axis in "xyz"),
           "unrecognized directional dependency")
    xyz = [edge[side+"_anchor_"+axis] for axis in "xyz"]
    _check(all(type(v) in (int, float) and math.isfinite(v) for v in xyz),
           "incomplete relationship anchor")
    value = _json(edge[side+"_dependencies"])
    _check(set(value) == {"points"} and isinstance(value["points"], list),
           "unsupported dependency on geometry or metadata")
    value["position"] = xyz
    return value


def _check_anchor(anchor, obj, point_ids):
    refs = anchor["points"]
    for item in refs:
        _check(isinstance(item, dict) and set(item) == {"array", "index"}
               and isinstance(item["index"], list)
               and all(type(i) is int and i >= 0 for i in item["index"]), "invalid point dependency")
    if obj["kind"] == "point_collection":
        _check(len(refs) == 1 and refs[0]["array"] == "point_ids"
               and len(refs[0]["index"]) == 1, "ambiguous collection point")
        key = (obj["uuid"], refs[0]["index"][0])
        _check(key in point_ids, "collection point missing from source index")
        return key
    h, w = obj["signature"]["shape_yx"]
    _check(len(refs) == 3 and all(x["array"] == "points" and len(x["index"]) == 2
           and x["index"][0] < h and x["index"][1] < w for x in refs)
           and len({tuple(x["index"]) for x in refs}) == 3, "invalid surface triangle")
    return None


def _record(edge, revision, position):
    _check(edge["kind"] == 3 and edge["approval_state"] == 0,
           "only pending point-surface links supported")
    record = _json(revision["record"])
    meta = _json(edge["meta"])
    detector = meta.get("detector")
    role = meta.get("point_collection_surface")
    _check(isinstance(detector, dict) and detector.get("name") == "point-collection-surface"
           and type(detector.get("version")) is int and detector["version"] == 1
           and meta.get("anchor_index_space") == "point_id"
           and isinstance(role, dict) and role.get("selection") == "largest_area"
           and role.get("winding_annotation") is None and role.get("winding_is_absolute") is False,
           "unsupported detector or winding metadata")
    ij = role.get("ij")
    _check(isinstance(ij, list) and len(ij) == 2
           and all(type(v) in (int, float) and math.isfinite(v) for v in ij),
           "invalid native surface location")
    expected = dict(uuid=_id(edge["uuid"]), kind="point-surface", approval_state="pending",
                    a=_id(edge["a_uuid"]), b=_id(edge["b_uuid"]), tags=[], meta=meta,
                    a_anchor=_anchor(edge, "a"), b_anchor=_anchor(edge, "b"),
                    version_generation=position["generation"])
    for field in ("version", "commit_sequence", "created_by", "created_at", "created_host",
                  "changed_by", "changed_at", "changed_host", "approved_by", "approved_at",
                  "approved_host", "approved_version"):
        expected[field] = edge[field]
    _check(_canonical(record) == _canonical(expected),
           "current relationship record differs from the pinned revision")
    record["version_store"] = position["store"]
    return record


def _pin(con, obj, side, revision, binding):
    key = revision[side+"_revision"]
    ver = _one(con, "SELECT * FROM object_versions WHERE revision_uuid=?", (key,))
    rev = _one(con, "SELECT * FROM object_revisions WHERE uuid=?", (key,))
    ref = obj["reference"]
    geom = revision[side+"_geometry"]
    _check(not obj["retired"] and rev["deleted"] == 0
           and _id(ver["object_uuid"]) == _id(rev["object_uuid"]) == ref["object"] == obj["uuid"]
           and _id(ver["generation"]) == ref["generation"] == binding["generation"]
           and 0 < ver["version"] <= ref["version"]
           and 0 < ver["commit_seq"] <= binding["commit"]
           and rev["geometry_uuid"] == geom and _id(geom) == obj["geometry_revision"],
           "unsupported or stale endpoint geometry or history")
    point = dict(store=ref["store"], generation=ref["generation"],
                 object=obj["uuid"], version=ver["version"])
    _check(point["store"] == binding["store"], "foreign endpoint pin")
    return point, _id(geom), _evidence(ver)


def edges(con, position, objects):
    """Return current, unambiguous pending detector link rows for the frozen store."""
    manifest = _one(con, "SELECT * FROM store_manifest")
    _check(manifest["schema_version"] == 22 and manifest["history_enabled"] == 1
           and manifest["generation"] == manifest["initial_generation"]
           and _id(manifest["generation"]) == position["generation"]
           and manifest["commit_sequence"] == position["commit_sequence"]
           and _id(_one(con, "SELECT uuid FROM store_identity")["uuid"]) == position["store"],
           "requires one local generation and matching schema-22 position")
    by_uuid = {r["uuid"]: r for r in objects}
    _check(len(by_uuid) == len(objects), "duplicate endpoint objects")
    _check(con.execute("SELECT 1 FROM edge_tags LIMIT 1").fetchone() is None,
           "tagged relationships are outside the fixture")
    from .db22 import check_source_index
    n_pairs = sum(obj["kind"] == "point_collection" for obj in objects)
    point_ids = set()
    if check_source_index(con, n_pairs):
        point_ids = {(_id(r["object_uuid"]), r["point_id"]) for r in con.execute(
            "SELECT object_uuid,point_id FROM source_points")}
    heads = defaultdict(list)
    for row in con.execute("SELECT * FROM object_relationship_heads ORDER BY edge_uuid,object_uuid"):
        heads[row["edge_uuid"]].append(row)
    version_rows = {}
    for row in con.execute("SELECT * FROM relationship_versions ORDER BY edge_uuid,version"):
        version_rows[row["edge_uuid"]] = row
    result, occupied = [], set()
    for edge in con.execute("SELECT * FROM edges ORDER BY uuid"):
        key = edge["uuid"]
        version = version_rows.pop(key, None)
        _check(version is not None and version["version"] == edge["version"]
               and version["generation"] == manifest["generation"]
               and (edge["version_generation"] or manifest["initial_generation"]) == version["generation"]
               and version["commit_seq"] == edge["commit_sequence"]
               and 0 < version["commit_seq"] <= position["commit_sequence"],
               "relationship head differs from its latest version")
        if edge["state"] == 2:
            _check(version["deleted"] == 1 and version["revision_uuid"] is None and key not in heads
                   and edge["kind"] == 3 and edge["approval_state"] == 0,
                   "ambiguous deleted relationship")
            continue  # Explicit historical tombstones are not current links.
        _check(edge["state"] == version["deleted"] == 0 and _id(key) not in by_uuid,
               "unsupported edge state or collision")
        revision_id = version["revision_uuid"]
        revision = _one(con, "SELECT * FROM relationship_revisions WHERE uuid=?", (revision_id,))
        current = heads.pop(key, [])
        _check(revision["edge_uuid"] == key and len(current) == 2
               and {r["object_uuid"] for r in current} == {edge["a_uuid"], edge["b_uuid"]}
               and all(r["relationship_uuid"] == revision_id for r in current),
               "inconsistent relationship ownership")
        record = _record(edge, revision, position)
        a, b = record["a"], record["b"]
        _check(a in by_uuid and b in by_uuid and a < b and
               {by_uuid[a]["kind"], by_uuid[b]["kind"]} == {"point_collection", "surface"},
               "invalid relationship endpoints")
        ref = dict(store=position["store"], generation=position["generation"],
                   relationship=record["uuid"], version=record["version"])
        out = dict(uuid=record["uuid"], kind=record["kind"], a=a, b=b, record=record,
                   reference=ref, record_sha256=_hash(record), meta_sha256=_hash(record["meta"]))
        sql = dict(edge=_evidence(edge), version=_evidence(version), revision=_evidence(revision),
                   heads=[_evidence(h) for h in current])
        for side in ("a", "b"):
            obj = by_uuid[record[side]]
            point = _check_anchor(record[side+"_anchor"], obj, point_ids)
            if point is not None:
                _check(point not in occupied, "multiple detector winners for one point")
                occupied.add(point)
            pin, geom, data = _pin(con, obj, side, revision, dict(
                store=position["store"], generation=position["generation"], commit=version["commit_seq"]))
            out[side+"_reference"], out[side+"_geometry_revision"] = pin, geom
            sql[side+"_version"] = data
        # History.cpp endpointApplies: live endpoints, no metadata keys, and
        # identical recorded and selected geometry. Never infer applicability
        # from the object version number or from proximity alone.
        out.update(applicable=True, sql22=sql)
        result.append(out)
    _check(not heads and not version_rows, "orphaned active relationship data")
    return result
