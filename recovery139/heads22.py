"""Strictly scoped readback of closed local Villa 54e1f07 schema-22 fixtures.

Accept only ordinary, history-enabled, single-generation stores. Every existing
object must have a current materialized, undeleted geometry. No writes, migrations,
extension loading, remote lookups or lookup by untrusted source paths.
"""
from contextlib import closing
from pathlib import Path
import sqlite3
from uuid import UUID

from .inventory import require, standalone


def uid(blob):
    return str(UUID(bytes=blob))


def position(con):
    row = con.execute("SELECT * FROM store_manifest WHERE singleton=1").fetchone()
    require(row and row["schema_version"] == 22 and row["history_enabled"] == 1 and
            row["generation"] == row["initial_generation"] and row["sealed"] == 0,
            "expected a single-generation history-enabled writable fixture")
    require(con.execute("SELECT dirty FROM store_write_state WHERE singleton=1").fetchone()[0] == 0,
            "dirty store")
    features = {r[0] for r in con.execute("SELECT name FROM store_required_features")}
    require(features == {"direct-geometry-v1", "binary-sha256-v1", "direct-endpoint-keys-v1",
                         "object-state-v1", "binary-uuid-v1"}, "unexpected store feature set")
    require(con.execute("PRAGMA quick_check").fetchall()[0][0] == "ok", "SQLite quick check failed")
    require(con.execute("PRAGMA foreign_key_check").fetchone() is None, "foreign-key inconsistency")
    store = con.execute("SELECT uuid FROM store_identity WHERE singleton=1").fetchone()
    return dict(store=uid(store[0]), generation=uid(row["generation"]),
                commit_sequence=row["commit_sequence"])


def heads(con, pos):
    selected = {}
    sql = """SELECT o.uuid id, o.storage_ref ref, o.commit_sequence committed,
             o.version ver, o.version_generation ver_gen, o.state state,
             v.generation generation, v.commit_seq sequence, h.revision_uuid rev,
             r.deleted deleted, r.geometry_uuid geometry
             FROM objects o
             JOIN object_heads h ON h.object_uuid=o.uuid
             JOIN object_revisions r ON r.uuid=h.revision_uuid AND r.object_uuid=o.uuid
             JOIN object_versions v ON v.revision_uuid=h.revision_uuid
             AND v.object_uuid=o.uuid AND v.version=o.version"""
    for row in con.execute(sql):
        key = uid(row["id"])
        require(key not in selected and row["state"]==0 and row["deleted"]==0,
                "ambiguous, retired or deleted object")
        require(row["ver_gen"] in (None,row["generation"]) and uid(row["generation"])==pos["generation"]
                and 0 < row["sequence"] == row["committed"] <= pos["commit_sequence"]
                and row["geometry"] and uid(row["geometry"]) == row["ref"],
                "object version, frame or geometry head differs")
        selected[key] = dict(object_uuid=key, uuid=uid(row["rev"]), deleted=False,
                             geometry_revision=row["ref"], version=row["ver"], store=pos["store"],
                             generation=pos["generation"], commit_sequence=row["sequence"])
    for sql in ["SELECT uuid FROM objects","SELECT object_uuid FROM object_heads",
                "SELECT DISTINCT object_uuid FROM object_revisions",
                "SELECT DISTINCT object_uuid FROM object_versions",
                "SELECT DISTINCT record_uuid FROM store_changes WHERE record_kind='object'"]:
        require({uid(r[0]) for r in con.execute(sql)} == set(selected),
                "unaccounted or missing object history")
    require(con.execute("SELECT 1 FROM object_revisions WHERE deleted<>0 LIMIT 1").fetchone() is None,
            "deleted object history requires project review")
    return selected


def inspect(replica, keys, export=False):
    from .db22 import objects
    from .edges22 import edges
    standalone(replica)
    with closing(sqlite3.connect(Path(replica).resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("PRAGMA query_only=ON")
        pos = position(con)
        records = heads(con, pos)
        items = objects(con, pos)
        require(len(items) == len(records) and {item["uuid"] for item in items} == set(records),
                "object list differs from the visible heads")
        for obj in items:
            rec = records[obj["uuid"]]
            require(all(obj["reference"][k]==rec[k] for k in ("store","generation","version"))
                    and obj["geometry_revision"]==rec["geometry_revision"], "incorrect object head")
        links = edges(con, pos, items)
        reserved = {k:records.get(k) for k in sorted(keys)}
    if export:
        from .export_check import check_export
        check_export(replica, items, replica.parent)
    return dict(position=pos, objects=items, relationships=links, reserved=reserved)

