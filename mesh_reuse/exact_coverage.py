"""Surface inventory for isolated copies of fresh Villa 54e1f07 CLI imports.

No stores are opened on the caller's behalf except the one closed regular file
explicitly supplied. This is deliberately narrower than a general Villa reader:
single generation, one v1 surface per commit, no links or edits, default tiles.
The result is private. It proves internal coverage, not which files were
originally imported. Independently verify every UUID, frame and native exported
array against an approved batch. A listed mark is NOT permission to reuse it.
"""
from contextlib import closing
from hashlib import file_digest, sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import struct
from uuid import RFC_4122, UUID, uuid5


# Sorted SQLite schema tuples (type, name, tbl_name, sql), excluding only the
# exact SQLite statistics table. Villa creates the PCL source index lazily.
SCHEMAS = {
    "bc7bccaff80902904154d732bcaf9fd090867218b8e62631b13461e9295e58d9": False,
    "974f7b0ab2d623a9508d28ebde1c8f751bb22380b507ec182052b599b1207114": True,
}
FEATURES = {"direct-geometry-v1", "binary-sha256-v1", "direct-endpoint-keys-v1",
            "object-state-v1", "binary-uuid-v1"}
EMPTY = ("object_head_records object_tags fibers tracks edges edge_tags "
         "relationship_versions relationship_revisions object_relationship_heads "
         "object_relationship_deltas geometry_deltas geometry_materializations "
         "geometry_current_chunks history_dirty_objects history_dirty_edges "
         "history_expected history_checked history_required history_validated_edges").split()
SINGLE = ("objects surfaces object_heads object_versions object_revisions "
          "geometry_revisions store_changes store_commits transaction_receipts").split()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode()


def _json(text):
    def unique(items):
        obj = dict(items)
        _require(len(items) == len(obj), "duplicate JSON key")
        return obj
    _require(type(text) is str, "expected text metadata")
    obj = json.loads(text, object_pairs_hook=unique)
    _canonical(obj)  # rejects nonfinite numbers
    return obj


def _id(value):
    key = UUID(bytes=value) if type(value) is bytes else UUID(value)
    _require(key.variant == RFC_4122 and (type(value) is bytes or str(key) == value),
             "invalid or noncanonical UUID")
    return str(key)


def _same(left, right, reason):
    _require(_canonical(left) == _canonical(right), reason)


def _stat(path):
    for node in (*reversed(path.parents), path):
        s = node.lstat()
        kind = stat.S_ISREG if node == path else stat.S_ISDIR
        _require(kind(s.st_mode) and not (getattr(s, "st_file_attributes", 0) &
                 stat.FILE_ATTRIBUTE_REPARSE_POINT), "expected an unlinked local file")
    _require(s.st_nlink == 1, "hard-linked copy refused")
    for suffix in ("-wal", "-shm", "-journal", "-owner"):
        _require(not os.path.lexists(str(path) + suffix), "supply a closed sidecar-free copy")
    return s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns


def _hash(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def _one(c, sql, args=()):
    rows = c.execute(sql, args).fetchmany(2)
    _require(len(rows) == 1, "expected exactly one result for " + sql.split("FROM")[-1])
    return rows[0]


def _count(c, name, n):
    _require(_one(c, "SELECT count(*) FROM " + name)[0] == n, "unexpected coverage in " + name)


def _schema(c):
    _require(_one(c, "PRAGMA application_id")[0] == 0x56434F42 and
             _one(c, "PRAGMA user_version")[0] == 22, "not a schema-22 Villa file")
    stats = ("table", "sqlite_stat1", "sqlite_stat1", "CREATE TABLE sqlite_stat1(tbl,idx,stat)")
    rows = [tuple(r) for r in c.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name") if tuple(r) != stats]
    digest = sha256(_canonical(rows)).hexdigest()
    _require(digest in SCHEMAS, "unrecognized, extended, partitioned or composed schema")
    return digest


def _position(c):
    schema = _schema(c)
    _require(_one(c, "PRAGMA integrity_check")[0] == "ok" and
             c.execute("PRAGMA foreign_key_check").fetchone() is None, "SQLite consistency failure")
    _require({r[0] for r in c.execute("SELECT name FROM store_required_features")} == FEATURES,
             "additional or missing store features")
    m = _one(c, "SELECT * FROM store_manifest")
    _require(m["schema_version"] == 22 and m["history_enabled"] == m["spatial_enabled"] == 1
             and m["sealed"] == m["feed_start"] == 0 and m["generation"] == m["initial_generation"]
             and _one(c, "SELECT dirty FROM store_write_state")[0] == 0, "unsupported store state")
    n = m["commit_sequence"]
    _require(type(n) is int and n > 0, "expected at least one imported surface")
    store = _one(c, "SELECT uuid FROM store_identity")[0]
    db = _one(c, "SELECT uuid,schema_version FROM database_identity")
    _require(db[1] == 22 and _id(db[0]) != _id(store), "invalid database identity")
    generation = _one(c, "SELECT generation,after_sequence,reason FROM history_generations")
    _require(tuple(generation) == (m["generation"], 0, "created"), "generation reset or imported history")
    allocator = _one(c, "SELECT name,namespace_uuid,lower_bound,upper_bound,next_id FROM key_allocators")
    _require(tuple(allocator) == ("objects", store, 1, 2**63-1, n+1), "nondefault or skipped object IDs")
    for table in EMPTY:
        _count(c, table, 0)
    if SCHEMAS[schema]:
        for table in ("source_collections","source_points","source_identity_dirty"):
            _count(c, table, 0)
    for table in SINGLE:
        _count(c, table, n)
    _count(c, "journal", 2*n)
    return dict(store=_id(store), generation=_id(m["generation"]), commit_sequence=n)


def _geometry(c, obj, detail, seen):
    g = _one(c, "SELECT * FROM geometry_revisions WHERE object_uuid=?", (obj["uuid"],))
    text = g["manifest"]
    _require(g["parent_uuid"] is None and g["object_version"] == 1 and
             _id(g["uuid"]) == obj["storage_ref"] and text == obj["geometry_manifest"] and
             sha256(text.encode()).digest() == g["content_hash"] and
             g["content_hash"].hex() == obj["data_checksum"], "wrong geometry owner or hash")
    manifest = _json(text)
    arrays = manifest["arrays"]
    _require(set(manifest) == {"format_version","coordinate_system","kind","arrays","attributes"}
             and manifest["kind"] == "surface" and manifest["coordinate_system"] == "source_xyz"
             and type(manifest["format_version"]) is int and manifest["format_version"] == 1
             and set(manifest["attributes"]) == {"scale"}
             and set(arrays) in ({"points"}, {"points","mark"}), "unsupported surface or channel")
    scale = manifest["attributes"]["scale"]
    _require(type(scale) is list and len(scale) == 2 and
             all(type(x) in (int,float) and math.isfinite(x) and x > 0 for x in scale)
             and struct.unpack("<ff", struct.pack("<ff", *scale)) == (detail["scale"],detail["scale_y"]),
             "wrong scale")
    h, w = detail["grid_height"], detail["grid_width"]
    _require(type(h) is int and type(w) is int and min(h,w) > 0, "invalid grid extent")
    declared = []
    for name, a in sorted(arrays.items()):
        channels, dtype, stride = ([3], "<f4", 12) if name == "points" else ([], "|u1", 1)
        keys = a["chunks"]
        _require(type(keys) is list and len(keys) == ((h+127)//128)*((w+127)//128), "wrong tile count")
        _same(a, dict(shape=[h,w,*channels], dtype=dtype, byte_length=h*w*stride, chunks=keys,
                      storage=dict(version=1, layout="tiles", tile_size=128)), "unsupported tile layout")
        for i, key in enumerate(keys):
            _require(type(key) is str and re.fullmatch("[0-9a-f]{64}", key), "invalid chunk digest")
            y,x = divmod(i,(w+127)//128)
            length = stride * min(128,h-128*y) * min(128,w-128*x)
            hashed = bytes.fromhex(key)
            declared.append((name,i,hashed))
            if hashed not in seen:
                raw = _one(c, "SELECT data FROM geometry_chunks WHERE hash=?", (hashed,))[0]
                _require(sha256(raw).digest() == hashed, "incorrect tile digest")
                seen[hashed] = len(raw)
            _require(seen[hashed] == length, "incorrect tile length")
    actual = [tuple(r) for r in c.execute(
        "SELECT array_name,chunk_index,hash FROM geometry_revision_chunks "
        "WHERE revision_uuid=? ORDER BY array_name,chunk_index", (g["uuid"],))]
    _require(declared == actual, "incomplete geometry index")
    return manifest, len(actual)


def _record(row, detail, pos):
    _require(row["kind"] == "surface" and row["state"] == 0 and row["lifecycle_epoch"] == ""
             and row["approval_state"] == "pending" and row["storage_kind"] == "sqlite"
             and row["version"] == row["format_version"] == 1
             and all(row[k] is None for k in ("approved_by","approved_at","approved_host","approved_version")),
             "expected a pending, active, unedited surface")
    _require(row["version_generation"] is None or _id(row["version_generation"]) == pos["generation"],
             "object generation mismatch")
    name = row["name"]
    _require(type(name) is str and name.strip() and not any(x in name for x in ("/","\\","\0")),
             "invalid object title")
    meta = _json(row["meta"])
    _require(set(meta) == {"coordinates","source"} and type(meta["source"]) is dict,
             "unexpected source metadata")
    coords = meta["coordinates"]
    _require(set(coords) == {"volume_uuid","scale_factor"} and type(coords["volume_uuid"]) is str
             and coords["volume_uuid"] and coords["volume_uuid"] == row["coordinate_volume"]
             and type(coords["scale_factor"]) in (int,float) and coords["scale_factor"] > 0
             and coords["scale_factor"] == row["coordinate_scale"], "unknown or conflicting volume or scale. Check the trusted frame before creating a new test copy")
    source = meta["source"]
    if source and source != {"segment_ink_source_uuid":"output_tifxyz"}:
        _require(set(source) == {"uuid_derivation"}, "unexpected source metadata")
        derivation = source["uuid_derivation"]
        _require(set(derivation) == {"namespace","name"} and derivation["name"].startswith("patch:")
                 and len(derivation["name"]) > 6 and
                 uuid5(UUID(_id(derivation["namespace"])), derivation["name"]).bytes == row["uuid"],
                 "declared UUID derivation does not own the object")
    surface = dict(grid_height=detail["grid_height"], grid_width=detail["grid_width"],
                   area=detail["area"], scale=[detail["scale"], detail["scale_y"]],
                   bbox=[detail["bbox_"+end+"_"+axis] for end in ("min","max") for axis in "xyz"])
    raw = {k:v for k,v in dict(row).items() if k not in
           {"id","state","geometry_manifest","coordinate_volume","coordinate_scale"}}
    raw.update(uuid=_id(row["uuid"]), meta=meta, version_generation=pos["generation"],
               retired=False, tags=[], surface=surface)
    return raw


def _publication(c, row, pos, rec, previous_time):
    key = row["uuid"]
    seq = row["commit_sequence"]
    r = _one(c, """SELECT h.revision_uuid head, r.*, v.commit_seq, v.generation, v.version
        FROM object_heads h JOIN object_revisions r ON r.uuid=h.revision_uuid AND r.object_uuid=h.object_uuid
        JOIN object_versions v ON v.revision_uuid=r.uuid AND v.object_uuid=r.object_uuid
        WHERE h.object_uuid=?""", (key,))
    _require(r["version"] == 1 and r["commit_seq"] == seq and _id(r["generation"]) == pos["generation"]
             and r["parent_uuid"] is None and r["metadata_complete"] == 1 and r["deleted"] == 0
             and _id(r["geometry_uuid"]) == row["storage_ref"], "tombstone or inconsistent head")
    _same(_json(r["metadata_delta"]), rec, "materialized object differs from its sole revision")
    change = _one(c, "SELECT position,record_kind,record_uuid,version,deleted FROM store_changes WHERE seq=?", (seq,))
    _require(tuple(change) == (0,"object",key,1,0), "expected a single creation")
    commit = _one(c, "SELECT * FROM store_commits WHERE seq=?", (seq,))
    _require(commit["generation"] == r["generation"] and type(r["published_at_us"]) is int
             and previous_time < r["published_at_us"] == commit["published_at_us"], "invalid commit history")
    ref = dict(store=pos["store"], generation=pos["generation"], object=rec["uuid"], version=1)
    receipt = _one(c, "SELECT * FROM transaction_receipts WHERE request_uuid=?", (commit["request_uuid"],))
    _require(receipt["commit_seq"] == seq and receipt["generation"] == r["generation"]
             and re.fullmatch("[0-9a-f]{64}",receipt["digest"]), "missing original ingestion receipt")
    _same(_json(receipt["receipt"]), dict(request_uuid=_id(commit["request_uuid"]), store_uuid=pos["store"],
           generation=pos["generation"], commit_sequence=seq, created=[rec["uuid"]], objects={rec["uuid"]:1},
           object_references={rec["uuid"]:ref}, relationships={}), "unexpected creation receipt")
    journal = [tuple(t) for t in c.execute(
        "SELECT record_uuid,record_kind,change_kind,approval_state,approved_by,approved_at,approved_host,"
        "approved_version FROM journal WHERE commit_sequence=? ORDER BY seq", (seq,))]
    _require(journal == [(key,"surface",op,"pending",None,None,None,None) for op in ("upsert","geometry")],
             "unexpected object journal")
    return ref, _id(r["head"]), r["published_at_us"]


def _inventory(c):
    pos = _position(c)
    seen, frames, namespaces, names = {}, set(), set(), set()
    objects = []
    slots = time = 0
    for seq, row in enumerate(c.execute("SELECT * FROM objects ORDER BY commit_sequence"), 1):
        _require(row["id"] == seq == row["commit_sequence"], "missing or duplicated object or commit ID")
        detail = _one(c, "SELECT * FROM surfaces WHERE object_id=?", (row["id"],))
        rec = _record(row, detail, pos)
        meta = rec["meta"]
        frame = meta["coordinates"]
        frames.add((frame["volume_uuid"],frame["scale_factor"]))
        if "uuid_derivation" in meta["source"]:
            namespaces.add(meta["source"]["uuid_derivation"]["namespace"])
        _require(len(frames) == 1 and len(namespaces) <= 1, "mixed coordinate frames or derivations")
        _require(row["name"].casefold() not in names, "repeated or case-ambiguous surface title")
        names.add(row["name"].casefold())
        ref, rev, time = _publication(c, row, pos, rec, time)
        manifest, count = _geometry(c, row, detail, seen)
        slots += count
        rec["version_store"] = pos["store"]
        objects.append(dict(id=seq, uuid=rec["uuid"], kind="surface", name=rec["name"], record=rec,
                            reference=ref, object_revision=rev, geometry_revision=row["storage_ref"],
                            geometry_manifest=manifest, manifest_sha256=row["data_checksum"],
                            source=meta["source"], coordinates=frame,
                            channels=sorted(set(manifest["arrays"])-{"points"})))
    _count(c, "geometry_revision_chunks", slots)
    _count(c, "geometry_chunks", len(seen))
    _require(len(objects) == pos["commit_sequence"], "missing surface")
    return dict(position=pos, objects=objects)


def verify_exact_coverage(db):
    """Return checked native rows from an isolated, sidecar-free local copy.

    Caller must pin the file digest independently and check every returned
    surface against a trusted source. The file must not be in active use.
    """
    path = Path.cwd() / Path(db)
    try:
        initial = _stat(path)
        checksum = _hash(path)
        _require(_stat(path) == initial, "copy changed during hashing")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as c:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("PRAGMA query_only=ON")
            c.execute("PRAGMA temp_store=MEMORY")
            result = _inventory(c)
        _require(_stat(path) == initial and _hash(path) == checksum and _stat(path) == initial,
                 "copy changed during inventory")
        return dict(snapshot_sha256=checksum, **result)
    except (sqlite3.DatabaseError, OSError, KeyError, TypeError, IndexError, AttributeError,
            OverflowError, RecursionError, struct.error) as exc:
        raise ValueError("unreadable or unsupported isolated surface store") from exc
