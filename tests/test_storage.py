"""Fictitious SQLite rows only. Never open a native file or run Villa."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
from uuid import UUID

import pytest

from ink_owner import ink_history, plan


UID = UUID("00000000-0000-4000-8000-000000000001")
ROW = dict(id=1, uuid=str(UID), reference={"version": 2})


def _history(connect, changes):
    db = connect(":memory:")
    # Only columns used by history_sha, plus one representative pin per table.
    for table, key in (
        ("objects", "uuid"), ("surfaces", "object_id"), ("object_heads", "object_uuid"),
        ("object_head_records", "object_uuid"), ("object_revisions", "object_uuid"),
        ("object_versions", "object_uuid"), ("journal", "record_uuid"),
        ("store_changes", "record_uuid"), ("store_commits", "seq"),
        ("transaction_receipts", "commit_seq"),
    ):
        db.execute(f"CREATE TABLE {table} ({key}, pin)")
        db.execute(f"INSERT INTO {table} VALUES (?, 'owner')",
                   (1 if key in {"object_id", "seq", "commit_seq"} else UID.bytes,))
    db.executescript("""
        CREATE TABLE geometry_revisions (object_uuid, uuid, parent);
        CREATE TABLE geometry_revision_chunks (revision_uuid, name, hash);
        INSERT INTO geometry_revision_chunks VALUES (1,'points',x'AA'),(2,'ink',x'BB');
        INSERT INTO store_commits VALUES (2,'second');
    """)
    db.executemany("INSERT INTO geometry_revisions VALUES (?,?,?)",
                   [(UID.bytes, 1, None), (UID.bytes, 2, 1)])
    db.executescript(changes)
    return db


def test_earlier_pins_change_despite_same_displayed_owner(monkeypatch):
    connect = sqlite3.connect
    fake = Path("never-open.vcobj").absolute()

    def fingerprint(changes=""):
        def sandbox(path, *, uri):
            assert uri and path == fake.as_uri() + "?mode=ro&immutable=1"
            return _history(connect, changes)
        monkeypatch.setattr(plan.sqlite3, "connect", sandbox)
        return plan.history_sha(fake, ROW)

    original = fingerprint()
    assert fingerprint("""
        INSERT INTO store_commits VALUES (3,'later addition');
        INSERT INTO transaction_receipts VALUES (3,'later addition');
        INSERT INTO geometry_revisions VALUES (x'FF',3,NULL);
        INSERT INTO geometry_revision_chunks VALUES (3,'ink',x'CC');
        UPDATE store_commits SET rowid=4 WHERE seq=1;
    """) == original
    for sql in (
        "UPDATE geometry_revision_chunks SET hash='aa' WHERE revision_uuid=1",
        "UPDATE geometry_revision_chunks SET name='ink_alt' WHERE revision_uuid=2",
        "UPDATE geometry_revisions SET parent=NULL WHERE uuid=2",
        "UPDATE transaction_receipts SET pin='different'",
        "DELETE FROM object_versions",
        "UPDATE store_commits SET pin='different' WHERE seq=2",
    ):
        assert fingerprint(sql) != original, sql


def test_shared_tile_cache_never_hides_a_corrupt_corner(monkeypatch):
    monkeypatch.setattr(ink_history, "SHAPE", (129, 129))
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE geometry_chunks (hash BLOB PRIMARY KEY, data BLOB)")
        seen = {}
        for name, corner in (("ink", b"D"), ("ink_alt", b"E")):
            # Both channels share three physical chunks. Only the 1x1 edge differs.
            tiles = [b"A"*16384, b"B"*128, b"C"*128, corner]
            keys = [sha256(t).digest() for t in tiles]
            db.executemany("INSERT OR IGNORE INTO geometry_chunks VALUES (?,?)", zip(keys, tiles))
            descriptor = dict(shape=[129,129], byte_length=129**2, dtype="|u1",
                              chunks=[k.hex() for k in keys],
                              storage=dict(version=1, layout="tiles", tile_size=128))
            pixels = (b"A"*128 + b"B")*128 + b"C"*128 + corner
            digest = sha256(pixels).hexdigest()
            assert ink_history.check_plane(db, descriptor, digest, seen) == keys, name
        assert len(seen) == 5 and seen[keys[-1]] == 1
        db.execute("UPDATE geometry_chunks SET data=? WHERE hash=?", (b"D", keys[-1]))
        with pytest.raises(ValueError, match="corrupt tile"):
            ink_history.check_plane(db, descriptor, digest, seen)
