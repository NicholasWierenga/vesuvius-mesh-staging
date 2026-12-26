"""Independent read-only proof for a single PHerc. 841 w00 replay.

Both snapshots must be separately authenticated, closed local test copies.
The first contains exactly one bare w00 import. The second has one or two
subsequent single-channel CLI publications, then optionally both untouched
companions. All coordinates, ownership and decoded synthetic pixels are
pinned. Do not use as a general edited-store reader.
"""
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import struct
from uuid import UUID, uuid5

from mesh_reuse import exact_coverage as cov
from mesh_reuse.exact_coverage import _count, _id, _json, _one, _require, _same

if __package__:
    from .ink_history import check_expected, check_plane, _tiles
else:
    from ink_history import check_expected, check_plane, _tiles

VOLUME = "20250821151531"
SUFFIX = "-on-" + VOLUME + "-9.366um"
XYZ = {
    "20260220213127" + SUFFIX: (211, 238, "31eb2514548e0ef91f610bca909e951f59b7155722b822530d34d39d827b6943"),
    "20260220214732" + SUFFIX: (232, 236, "6692dea0deeba4c5b80769cef03bebe378acdee3854fbe6eb5dd6143088a5291"),
    "20260221022814" + SUFFIX: (188, 245, "2f7effba67eb81d1f6e42b5f6a1238adcce7c0a564ebbfb09bcba63eb2692075"),
}
FIRST = next(iter(XYZ))
SEGMENT = UUID("6f0c1d52-3b1e-5e7a-9f43-5e9a1c0b7d21")
OWNER = str(uuid5(SEGMENT, "mesh/" + FIRST + ".tifxyz/output_tifxyz"))
W00_OWNER = str(uuid5(SEGMENT, "PHerc0841_w00/20260220213127-w00/output_tifxyz"))
TITLES = {OWNER:FIRST, W00_OWNER:"20260220213127-w00-store"}
SURVEY = UUID("212d67e5-823b-5a4f-978e-c8d42180cc89")


@contextmanager
def _snapshot(file, pin):
    path = Path.cwd() / file
    stamp = cov._stat(path)
    _require(cov._hash(path) == pin and stamp == cov._stat(path), "wrong closed copy")
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as c:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("PRAGMA query_only=ON")
            c.execute("PRAGMA temp_store=MEMORY")
            yield c
    finally:
        _require(cov._hash(path) == pin and stamp == cov._stat(path), "copy changed during check")


def _bare(c, obj, seen):
    """Authenticate complete little-endian row-major XYZ against the three pinned TIFF triples."""
    if obj["uuid"] in TITLES:
        _require(obj["name"] == TITLES[obj["uuid"]], "title does not match the registered owner")
        title, uid = FIRST, obj["uuid"]
    else:
        title = obj["name"]
        _require(title in XYZ and title != FIRST, "unexpected companion title")
        uid = str(uuid5(SURVEY, "patch:"+title+".tifxyz"))
    source = {"segment_ink_source_uuid":"output_tifxyz"} if title == FIRST else {}
    h, w, pin = XYZ[title]
    m = obj["geometry_manifest"]
    _require(obj["uuid"] == uid and obj["source"] == source and obj["channels"] == []
             and obj["coordinates"] == dict(volume_uuid=VOLUME, scale_factor=1)
             and m["attributes"]["scale"] == [0.05, 0.05], "unexpected owner, frame or scale")
    points = m["arrays"]["points"]
    _require(points["shape"] == [h, w, 3], "unexpected grid dimensions")
    return len(_tiles(c, points, (h, w, 3), "<f4", 12, seen, pin))


def _rows(c, table):
    return Counter(map(tuple, c.execute("SELECT * FROM "+table)))


def _coverage(b, c, start, edits):
    schema = cov._schema(c)
    _require(schema == cov._schema(b) and _one(c, "PRAGMA integrity_check")[0] == "ok"
             and c.execute("PRAGMA foreign_key_check").fetchone() is None, "invalid SQLite state")
    n = _one(c, "SELECT count(*) FROM objects")[0]
    _require(n in (1, 3), "expected w00 alone or all three pinned surfaces")
    commits = n + edits
    # Preserve the whole bare baseline and all empty relationship/edit tables.
    for table in ("store_identity", "database_identity", "history_generations", "store_write_state",
                  "store_required_features"):
        _require(_rows(b, table) == _rows(c, table), "store identity or lineage changed")
    for table, field, value in (("store_manifest", "commit_sequence", commits),
                                ("key_allocators", "next_id", n+1)):
        left = dict(_one(b, "SELECT * FROM "+table))
        left[field] = value
        _require(dict(_one(c, "SELECT * FROM "+table)) == left, "unexpected "+table)
    for table in cov.EMPTY:
        _count(c, table, int(table == "object_head_records"))
    if cov.SCHEMAS[schema]:
        for table in ("source_collections", "source_points", "source_identity_dirty"):
            _count(c, table, 0)
    for table in cov.SINGLE:
        _count(c, table, n if table in ("objects","surfaces","object_heads","transaction_receipts") else commits)
    _count(c, "journal", 2*n + edits)
    for table in ("surfaces", "object_versions", "object_revisions", "geometry_revisions",
                  "geometry_revision_chunks", "store_changes", "store_commits", "transaction_receipts", "journal"):
        _require(_rows(b, table) <= _rows(c, table), "lost or changed original "+table)
    return n, dict(start, commit_sequence=commits)

def _publication(c, key, v, parent, geom, gen, time, record):
    """Require precisely one low-level geometry write, never a second ingest."""
    r = _one(c, "SELECT r.*,v.generation,v.commit_seq FROM object_versions v JOIN object_revisions r "
             "ON r.uuid=v.revision_uuid AND r.object_uuid=v.object_uuid WHERE v.object_uuid=? AND v.version=?",
             (key, v))
    change = _one(c, "SELECT position,record_kind,record_uuid,version,deleted FROM store_changes WHERE seq=?", (v,))
    commit = _one(c, "SELECT * FROM store_commits WHERE seq=?", (v,))
    j = _one(c, "SELECT * FROM journal WHERE commit_sequence=?", (v,))
    _require(r["seq"] == r["commit_seq"] == v and r["parent_uuid"] == parent
             and r["deleted"] == 0 and r["metadata_complete"] == 1
             and r["geometry_uuid"] == geom["uuid"] and r["generation"] == commit["generation"] == gen
             and commit["request_uuid"] is None and tuple(change) == (0, "object", key, v, 0)
             and time < r["published_at_us"] == commit["published_at_us"], "wrong publication or history")
    _require(j["seq"] == v+1 and j["record_uuid"] == key and j["record_kind"] == "surface"
             and j["change_kind"] == "geometry" and j["approval_state"] == "pending"
             and all(j[k] is None for k in ("approved_by","approved_at","approved_host","approved_version"))
             and j["author"] == commit["author"] == geom["created_by"]
             and j["hostname"] == commit["host"] == geom["created_host"], "wrong geometry journal")
    patch = _json(r["metadata_delta"])
    changed_at = next((p["value"] for p in patch if p["path"] == "/changed_at"), record["changed_at"])
    published = datetime.fromtimestamp(r["published_at_us"]//1_000_000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _require(record["changed_at"] <= geom["created_at"] <= changed_at <= j["timestamp"] <= published,
             "unexpected edit timestamps")
    updated = dict(record, version=v, commit_sequence=v, storage_ref=_id(geom["uuid"]),
                   data_checksum=geom["content_hash"].hex(), changed_by=j["author"],
                   changed_host=j["hostname"], changed_at=changed_at)
    wanted = [dict(op="replace", path="/"+k, value=updated[k])
              for k in sorted(record) if updated[k] != record[k]]
    _same(patch, wanted, "channel update includes an unrelated object edit")
    return r["uuid"], r["published_at_us"], updated


def _owner(b, c, bare, channels, seen):
    """Validate the complete additive chain, including every inherited pointer."""
    key = UUID(bare["uuid"]).bytes
    gen = UUID(bare["reference"]["generation"]).bytes
    old = dict(_one(b, "SELECT * FROM objects"))
    row = dict(_one(c, "SELECT * FROM objects WHERE uuid=?", (key,)))
    geom_key = UUID(bare["geometry_revision"]).bytes
    rev = UUID(bare["object_revision"]).bytes
    time = _one(b, "SELECT published_at_us FROM object_revisions")[0]
    record = {k:v for k,v in bare["record"].items() if k != "version_store"}
    original = bare["geometry_manifest"]
    inherited = dict(points=dict(original["arrays"]["points"], source_revision=_id(geom_key)))
    slots = _bare(c, bare, seen)
    for v, (name, pin) in enumerate(channels.items(), 2):
        geom = _one(c, "SELECT * FROM geometry_revisions WHERE object_uuid=? AND object_version=?", (key,v))
        text = geom["manifest"]
        _require(geom["parent_uuid"] == geom_key and sha256(text.encode()).digest() == geom["content_hash"],
                 "changed or disconnected geometry chain")
        geom_key = geom["uuid"]
        manifest = _json(text)
        _require(name not in inherited and name in manifest["arrays"], "expected a new channel")
        desc = manifest["arrays"][name]
        _same(manifest, dict(original, arrays={**inherited, name:desc}),
              "changed grid, previous channel, inheritance or geometry attributes")
        keys = check_plane(c, desc, pin, seen)
        actual = [tuple(r) for r in c.execute(
            "SELECT array_name,chunk_index,hash FROM geometry_revision_chunks "
            "WHERE revision_uuid=? ORDER BY array_name,chunk_index", (geom_key,))]
        _require(actual == [(name,i,k) for i,k in enumerate(keys)], "incorrect channel index")
        slots += len(keys)
        # Geometry.cpp flattens inheritance to the original provider for each array.
        inherited[name] = dict(desc, source_revision=_id(geom_key))
        rev, time, record = _publication(c, key, v, rev, geom, gen, time, record)
    head = _one(c, "SELECT * FROM object_head_records WHERE object_uuid=?", (key,))
    _require(_one(c, "SELECT revision_uuid FROM object_heads WHERE object_uuid=?", (key,))[0]
             == head["revision_uuid"] == rev, "wrong current owner revision")
    _same(_json(head["record"]), record, "published head differs from reconstructed record")
    for k in ("version","commit_sequence","storage_ref","data_checksum","changed_by","changed_at","changed_host"):
        old[k] = record[k]
    old.update(version_generation=gen, geometry_manifest=text)
    _require(old == row, "unexpected current owner changes")
    obj = dict(bare, reference=dict(bare["reference"], version=v), object_revision=_id(rev),
               record=dict(record, version_store=bare["reference"]["store"]),
               geometry_revision=_id(geom_key), geometry_manifest=manifest,
               manifest_sha256=row["data_checksum"], channels=sorted(channels))
    return obj, slots, time


def _verify(b, c, uid, channels):
    initial = cov._inventory(b)
    _require(len(initial["objects"]) == 1 and initial["objects"][0]["uuid"] == uid,
             "expected a fresh, unmarked w00 import alone")
    n, pos = _coverage(b, c, initial["position"], len(channels))
    seen = {}
    owner, slots, time = _owner(b, c, initial["objects"][0], channels, seen)
    result = [owner]
    for i in range(2, n+1):
        row = _one(c, "SELECT * FROM objects WHERE id=?", (i,))
        detail = _one(c, "SELECT * FROM surfaces WHERE object_id=?", (i,))
        _require(row["commit_sequence"] == i+len(channels), "unexpected companion order")
        rec = cov._record(row, detail, pos)
        ref, rev, time = cov._publication(c, row, pos, rec, time)
        m, _ = cov._geometry(c, row, detail, seen)
        rec["version_store"] = pos["store"]
        obj = dict(id=i, uuid=rec["uuid"], kind="surface", name=rec["name"], record=rec,
                   reference=ref, object_revision=rev, geometry_revision=row["storage_ref"],
                   geometry_manifest=m, manifest_sha256=row["data_checksum"], source=rec["meta"]["source"],
                   coordinates=rec["meta"]["coordinates"], channels=sorted(set(m["arrays"])-{"points"}))
        slots += _bare(c, obj, seen)
        result.append(obj)
    _count(c, "geometry_revision_chunks", slots)
    _count(c, "geometry_chunks", len(seen))
    return dict(position=pos, objects=result)


def verify_additive(before, after, expected, *, before_sha256, after_sha256):
    """Check pinned snapshots. expected is {owner_uuid: {channel: decoded_sha256}} in edit order."""
    uid, channels = check_expected(expected)
    _require(uid in TITLES and before_sha256 != after_sha256, "wrong subject or identical snapshots")
    try:
        with _snapshot(before, before_sha256) as b, _snapshot(after, after_sha256) as c:
            result = _verify(b, c, uid, channels)
        return dict(snapshot_sha256=after_sha256, **result)
    except (sqlite3.DatabaseError, OSError, KeyError, AttributeError, IndexError, TypeError,
            OverflowError, RecursionError, struct.error) as exc:
        raise ValueError("unsupported or unreadable additive channel case") from exc
