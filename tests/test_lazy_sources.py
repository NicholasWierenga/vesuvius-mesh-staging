"""Surface-only schema-22 stores need not have a point-source index."""
from contextlib import closing
from itertools import combinations
import sqlite3
from uuid import UUID

import pytest

from recovery139.db22 import check_source_index, objects
from recovery139.edges22 import edges


GROUP = ("source_collections", "source_points", "source_identity_dirty")
OWNER = UUID("178bd75d-47cb-4dd9-a91e-b490ab15a95d")
GENERATION = UUID("5dcafa7e-379d-434b-9aa4-37efa80764c2")
POSITION = dict(store=str(OWNER), generation=str(GENERATION), commit_sequence=1)


def source_index(db, names):
    for name in names:
        db.execute(f"CREATE TABLE {name}(object_uuid BLOB, point_id INTEGER)")


@pytest.mark.parametrize("present", [False, True])
def test_no_collections_exercises_both_readers(present):
    # Only the tables actually queried by these two functions are needed.
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE store_manifest(singleton, schema_version, history_enabled,
                                        generation, initial_generation, commit_sequence);
            CREATE TABLE store_identity(singleton, uuid);
            CREATE TABLE objects(kind, uuid);
            CREATE TABLE edges(uuid);
            CREATE TABLE object_relationship_heads(edge_uuid,object_uuid);
            CREATE TABLE relationship_versions(edge_uuid,version);
        """)
        db.execute("INSERT INTO store_manifest VALUES (1,22,1,?,?,1)",
                   (GENERATION.bytes, GENERATION.bytes))
        db.execute("INSERT INTO store_identity VALUES(1,?)", (OWNER.bytes,))
        for name in ("geometry_deltas","geometry_current_chunks","geometry_materializations",
                     "object_tags","tracks","fibers","surfaces","geometry_revisions",
                     "geometry_chunks","geometry_revision_chunks","object_versions",
                     "object_revisions","object_head_records","edge_tags"):
            db.execute("CREATE TABLE "+name+"(id INTEGER)")
        if present:
            source_index(db,GROUP)
        db.execute("PRAGMA query_only=ON")
        before = db.total_changes
        assert objects(db,POSITION) == []
        assert edges(db,POSITION,[]) == []
        assert db.total_changes == before


@pytest.mark.parametrize("names", [*combinations(GROUP,1), *combinations(GROUP,2)])
def test_half_created_index_always_rejected(names):
    with closing(sqlite3.connect(":memory:")) as db:
        source_index(db, names)
        for n in (0,1):
            with pytest.raises(ValueError,match="source index"):
                check_source_index(db,n)


def test_absent_tables_with_pcl_and_orphan_rows_without_pcl():
    with closing(sqlite3.connect(":memory:")) as db:
        assert check_source_index(db,0) is False
        with pytest.raises(ValueError):
            check_source_index(db,1)
        source_index(db,GROUP)
        db.execute("INSERT INTO source_collections VALUES(NULL,0)")
        with pytest.raises(ValueError):
            check_source_index(db,0)
        with pytest.raises(ValueError):
            check_source_index(db,1)
        db.executemany("INSERT INTO source_points VALUES(NULL,?)",[(1,),(2,)])
        assert check_source_index(db,1) is True
        db.execute("INSERT INTO source_identity_dirty VALUES(NULL,0)")
        with pytest.raises(ValueError):
            check_source_index(db,1)

