"""Small in-memory SQL projections. These do not stand in for the native replay."""
from contextlib import closing
import json
import sqlite3
from uuid import UUID

import pytest

from marked139 import ledger


def make_additions(con):
    """Create a minimal, artificial 36-commit tail with no actual grid data."""
    con.executescript("""
        CREATE TABLE store_commits(seq,generation,request_uuid,author,host);
        CREATE TABLE transaction_receipts(commit_seq,generation,request_uuid,receipt);
        CREATE TABLE journal(seq,commit_sequence,record_uuid,record_kind,change_kind,approval_state);
        CREATE TABLE store_changes(seq,position,record_kind,record_uuid,version,deleted);
        CREATE TABLE relationship_versions(commit_seq);
    """)
    generation = UUID(int=100)
    pos = dict(commit_sequence=63, generation=str(generation), store=str(UUID(int=200)))
    items = [dict(uuid=ledger.OWNER, kind="surface", mark_history={"mark_commit_sequence":27})]
    for seq in range(28, 64):
        uid, request = UUID(int=seq), UUID(int=1000+seq)
        key = str(uid)
        ref = dict(generation=str(generation), store=pos["store"], object=key, version=1)
        items.append(dict(uuid=key, reference=ref, kind="surface",
                          record=dict(version=1, commit_sequence=seq, changed_by="A", changed_host="B")))
        receipt = dict(request_uuid=str(request), generation=str(generation), store_uuid=pos["store"],
                       commit_sequence=seq, created=[key], objects={key:1},
                       object_references={key:ref}, relationships={})
        args = (seq, generation.bytes, request.bytes)
        con.execute("INSERT INTO store_commits VALUES(?,?,?,'A','B')", args)
        con.execute("INSERT INTO transaction_receipts VALUES(?,?,?,?)",
                    (*args, json.dumps(receipt, separators=(",", ":"), sort_keys=True)))
        con.execute("INSERT INTO store_changes VALUES(?,0,'object',?,1,0)", (seq, uid.bytes))
        for i, op in enumerate(("upsert", "geometry")):
            con.execute("INSERT INTO journal VALUES(?,?,?,'surface',?,'pending')",
                        (seq*2+i, seq, uid.bytes, op))
    return pos, items


@pytest.mark.parametrize("sql", [
    "DELETE FROM journal WHERE seq=70",
    "UPDATE journal SET approval_state='accepted' WHERE seq=77",
    "UPDATE store_commits SET author='other' WHERE seq=33",
    "UPDATE store_changes SET version=2 WHERE seq=33",
    "UPDATE store_changes SET position=1 WHERE seq=63",
    "UPDATE transaction_receipts SET receipt='{}' WHERE commit_seq=36",
    "INSERT INTO transaction_receipts SELECT * FROM transaction_receipts WHERE commit_seq=34",
    "INSERT INTO relationship_versions VALUES(31)",
])
def test_one_new_surface_per_commit(sql):
    with closing(sqlite3.connect(":memory:")) as con:
        pos, items = make_additions(con)
        ledger.additions(con, pos, items)
        con.execute(sql)
        with pytest.raises(ValueError):
            ledger.additions(con, pos, items)


@pytest.mark.parametrize("field", ["version", "commit_sequence"])
def test_no_version_bump_or_hidden_transaction(field):
    with closing(sqlite3.connect(":memory:")) as con:
        pos, items = make_additions(con)
        items[4]["record"][field] += 1
        with pytest.raises(ValueError, match="one new version-1"):
            ledger.additions(con, pos, items)


@pytest.mark.parametrize("sql", [
    "UPDATE object_relationship_deltas SET revision_uuid=1000 WHERE edge_uuid=9",
    "DELETE FROM object_relationship_deltas WHERE edge_uuid=9",
    "UPDATE relationship_revisions SET a_revision=999 WHERE edge_uuid=11",
    "UPDATE store_changes SET deleted=1 WHERE record_uuid=40",
    "INSERT INTO store_changes SELECT * FROM store_changes WHERE record_uuid=3",
])
def test_membership_and_change_history(sql):
    with closing(sqlite3.connect(":memory:")) as con:
        con.executescript("""
            CREATE TABLE relationship_revisions(edge_uuid,uuid,a_revision,b_revision);
            CREATE TABLE object_relationship_deltas(revision_uuid,edge_uuid,relationship_uuid);
            CREATE TABLE object_versions(commit_seq,object_uuid,version);
            CREATE TABLE relationship_versions(commit_seq,edge_uuid,version,deleted);
            CREATE TABLE store_changes(seq,record_kind,record_uuid,version,deleted);
        """)
        for i in range(51):
            con.execute("INSERT INTO relationship_revisions VALUES(?,?,?,?)", (i, 51+i, 100+i, 200+i))
            for pin in (100+i, 200+i):
                con.execute("INSERT INTO object_relationship_deltas VALUES(?,?,?)", (pin, i, 51+i))
            con.execute("INSERT INTO relationship_versions VALUES(26,?,1,0)", (i,))
            con.execute("INSERT INTO store_changes VALUES(26,'relationship',?,1,0)", (i,))
        ledger.check_history(con)
        con.execute(sql)
        with pytest.raises(ValueError):
            ledger.check_history(con)


def test_unrecognized_sql_layout_refused(tmp_path):
    f = tmp_path/"sample.sqlite"
    with closing(sqlite3.connect(f)) as con:
        con.execute("CREATE TABLE objects(id PRIMARY KEY)")
    before = f.read_bytes()
    with pytest.raises(ValueError, match="schema"):
        ledger.check_schema(f)
    assert f.read_bytes() == before

