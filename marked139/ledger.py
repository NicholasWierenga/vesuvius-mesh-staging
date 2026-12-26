"""Closed-clone admission and exact one-surface-per-commit replay checks."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3
from uuid import UUID

from recovery139 import inventory
from .guard import OWNER, require

# Canonical JSON of the non-SQLite schema and location-independent PCL receipts.
SCHEMA = "c29e37eae7f05bdade88c0335f2fa4470068c0d190636ac90220b85dc8445b7c"
PAIRS = "5fe74c794a44d84405d9a2718c7e1fcc2e1acee956a3b939d321d76df0368a40"


def check_schema(path):
    """Read only closed, separately copied study files before native export."""
    uri = path.resolve(strict=True).as_uri()+"?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("PRAGMA query_only=ON")
        definitions = list(con.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"))
        require(inventory.digest(definitions) == SCHEMA, "unexpected Villa schema")
        for table in ("history_checked", "history_dirty_edges", "history_dirty_objects",
                      "history_expected", "history_required", "history_validated_edges"):
            require(con.execute("SELECT 1 FROM "+table+" LIMIT 1").fetchone() is None,
                    "unresolved history in "+table)


def check_points(items):
    """Pin native UUIDs, source IDs, point IDs and ordered coordinate bytes."""
    rows = {}
    for obj in items:
        if obj["kind"] == "point_collection":
            src = obj["source"]
            rows[obj["uuid"]] = [obj["arrays"], src["source_collection_id"],
                                 src["uuid_derivation"], Path(src["origin"]).name]
    require(len(rows) == 2423 and inventory.digest(rows) == PAIRS,
            "different point identities, source documents or coordinates")


def additions(con, position, items):
    """Check that the only later operations created the new surfaces."""
    mark = next(o for o in items if o["uuid"] == OWNER)
    cut = mark["mark_history"]["mark_commit_sequence"]
    added = sorted((o for o in items if o["kind"] == "surface" and o["uuid"] != OWNER),
                   key=lambda o: o["record"]["commit_sequence"])
    require(cut == 27 and len(added) in (0, 36)
            and position["commit_sequence"] == cut + len(added), "unexpected retry length")
    expected, journal = [], []
    generation = UUID(position["generation"]).bytes
    for seq, obj in enumerate(added, cut+1):
        uid, rec = obj["uuid"], obj["record"]
        key = UUID(uid).bytes
        require(rec["commit_sequence"] == seq and rec["version"] == obj["reference"]["version"] == 1,
                "expected one new version-1 surface per commit")
        expected.append((seq, 0, "object", key, 1, 0))
        for change in ("upsert", "geometry"):
            journal.append((seq, key, "surface", change, "pending"))
        rows = list(con.execute(
            "SELECT c.request_uuid,t.receipt FROM store_commits c JOIN transaction_receipts t "
            "ON c.request_uuid=t.request_uuid AND c.generation=t.generation AND c.seq=t.commit_seq "
            "WHERE c.seq=? AND c.generation=? AND c.author=? AND c.host=?",
            (seq, generation, rec["changed_by"], rec["changed_host"])))
        require(len(rows) == 1, "missing native creation receipt")
        request, receipt = rows[0]
        wanted = dict(commit_sequence=seq, created=[uid], generation=position["generation"],
                      object_references={uid:obj["reference"]}, objects={uid:1}, relationships={},
                      request_uuid=str(UUID(bytes=request)), store_uuid=position["store"])
        require(receipt == inventory.canonical(wanted).decode("ascii"), "unexpected native receipt")

    def later(query):
        return [tuple(r) for r in con.execute(query, (cut,))]

    require(later("SELECT seq,position,record_kind,record_uuid,version,deleted FROM store_changes "
                  "WHERE seq>? ORDER BY seq,position") == expected, "unexpected post-mark publication")
    require(later("SELECT commit_sequence,record_uuid,record_kind,change_kind,approval_state FROM journal "
                  "WHERE commit_sequence>? ORDER BY seq") == journal, "unexpected post-mark journal")
    for table, column in (("store_commits", "seq"), ("transaction_receipts", "commit_seq")):
        require(con.execute("SELECT count(*) FROM "+table+" WHERE "+column+">?", (cut,)).fetchone()[0]
                == len(added), "extra transaction after mark")
    require(not later("SELECT 1 FROM relationship_versions WHERE commit_seq>?"),
            "unexpected relationship version after mark")



def check_history(con):
    rows = list(con.execute(
        "SELECT edge_uuid,uuid,a_revision,b_revision FROM relationship_revisions"))
    expected = Counter((pin, edge, rev)
                       for edge, rev, a, b in rows for pin in (a, b))
    actual = Counter(map(tuple, con.execute(
        "SELECT revision_uuid,edge_uuid,relationship_uuid FROM object_relationship_deltas")))
    if len(expected) != 102 or expected != actual:
        raise ValueError("unexpected historical relationship membership")
    # This one-generation fixture has no compaction, deletion or extra
    # changes. Include multiplicity so missing and duplicate records fail.
    expected_changes = Counter(map(tuple, con.execute(
        "SELECT commit_seq,'object',object_uuid,version,0 FROM object_versions UNION ALL "
        "SELECT commit_seq,'relationship',edge_uuid,version,deleted FROM relationship_versions")))
    changes = Counter(map(tuple, con.execute(
        "SELECT seq,record_kind,record_uuid,version,deleted FROM store_changes")))
    if changes != expected_changes:
        raise ValueError("store change history disagrees with live versions")
