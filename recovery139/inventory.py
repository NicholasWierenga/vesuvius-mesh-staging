"""Capture a private, read-only inventory of a closed Villa 54e1f07 fixture.

A standalone schema-22 reader validates current records on a temporary replica.
The default also exports each surface via vc_object_export and checks the result.
No store path from an object record is followed. The JSON includes private data.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
from uuid import RFC_4122, UUID, uuid5


VILLA_REVISION = "54e1f07ad8097953035351f4b1db834ee1d59c99"
LEGACY = "output_tifxyz"
SIDECARS = ("-wal", "-shm", "-journal", "-owner")


def require(ok, text):
    if not ok:
        raise ValueError(text)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def filesystem_sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def check_kind(path, *, directory):
    s = path.lstat()
    require(not (stat.S_ISLNK(s.st_mode) or
                 getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
            f"links and reparse points not supported: {path}")
    ok = stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)
    require(ok, f"unexpected file type: {path}")
    return s


def checked_path(path, *, new=False):
    raw = Path.cwd() / path
    for parent in reversed(raw.parents):
        check_kind(parent, directory=True)
    path = Path(os.path.abspath(raw))
    if new:
        if os.path.lexists(path):
            raise FileExistsError(f"refusing to overwrite {path}")
    else:
        check_kind(path, directory=False)
    return path


def snapshot_stat(path):
    s = check_kind(path, directory=False)
    require(s.st_nlink == 1, "use a separate copy, not a hard link")
    for suffix in SIDECARS:
        require(not os.path.lexists(str(path) + suffix),
                f"snapshot has {suffix} sidecar; supply a separate, closed single-file copy")
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def standalone(replica):
    """Reject collection resolvers *before* opening a native read transaction.

    Matches Villa 54e1f07 Database.cpp and ObjectCollection.cpp. This check
    precedes any read of the version-specific object and graph tables.
    """
    uri = replica.absolute().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        require(conn.execute("PRAGMA application_id").fetchone() == (0x56434F42,)
                and conn.execute("PRAGMA user_version").fetchone() == (22,),
                "expected a Villa schema-22 standalone snapshot")
        row = conn.execute(
            "SELECT 1 FROM store_required_features WHERE name='collection-v1'").fetchone()
        require(row is None, "composed store refused: use a standalone snapshot")
        require(conn.execute(
            "SELECT 1 FROM store_required_features WHERE name='uuid-hash-routing-v1'"
        ).fetchone() is None, "partition routing refused: use a standalone snapshot")


def canonical_uuid(value):
    u = UUID(value)
    require(str(u) == value and u.variant == RFC_4122, "expected lowercase RFC UUID")
    return u


def reserved_keys(raw, namespace):
    """Never infer the original identity from the new folder name."""
    stage = json.loads(raw, object_pairs_hook=unique)
    ns = canonical_uuid(namespace)
    require(stage["schema_version"] == 1 and stage["namespace"] == namespace,
            "stage namespace or schema mismatch")
    rows = stage["surfaces"]
    require(isinstance(rows, list) and rows, "no staged surfaces")
    keys = {str(uuid5(ns, "patch:" + LEGACY))}
    for row in rows:
        obj = str(canonical_uuid(row["uuid"]))
        require(obj not in keys, "duplicate or legacy-alias stage identity")
        if row["action"] == "derived":
            require(obj == str(uuid5(ns, "patch:" + row["folder"])), "stage derivation mismatch")
        else:
            require(row["action"] == "preserved" and row["source_uuid"] == obj,
                    "unrecognized stage action")
        keys.add(obj)
    return keys


def inventory(snapshot, stage, namespace, output, expect_sha256=None, reader="cli"):
    src = checked_path(snapshot)
    manifest = checked_path(stage / "staging.json")
    dest = checked_path(output, new=True)
    require(dest.suffix.lower() == ".json" and not dest.is_relative_to(manifest.parent),
            "write the new private JSON outside the staging tree")
    raw = manifest.read_bytes()
    stage_hash = hashlib.sha256(raw).hexdigest()
    keys = reserved_keys(raw, namespace)
    initial = snapshot_stat(src)
    sha = filesystem_sha256(src)
    if expect_sha256 is not None:
        require(re.fullmatch("[0-9a-f]{64}", expect_sha256) and sha == expect_sha256,
                "unexpected snapshot SHA-256")
    require(snapshot_stat(src) == initial, "snapshot moved or changed during hashing")
    # All SQLite side effects, even read-side WAL setup, stay in this sandbox.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".closed-snapshot-") as tmp:
        replica = Path(tmp) / "copy.vcobj"
        with src.open("rb") as f, replica.open("xb") as out:
            while block := f.read(1024 * 1024):
                out.write(block)
        require(filesystem_sha256(replica) == sha and snapshot_stat(src) == initial,
                "snapshot changed during copying")
        standalone(replica)
        from .heads22 import inspect
        require(reader in {"cli", "schema22"}, "unknown verifier")
        report = inspect(replica, keys, export=(reader == "cli"))
        report["reader"] = reader
        require(set(report["reserved"]) == keys, "incomplete reserved-identity inventory")
        require(filesystem_sha256(replica) == sha, "temporary database content changed")
        report.update(schema_version=1, namespace=namespace, stage_sha256=stage_hash, snapshot_sha256=sha)
        payload = canonical(report) + b"\n"
        require(snapshot_stat(src) == initial and filesystem_sha256(src) == sha
                and snapshot_stat(src) == initial and filesystem_sha256(manifest) == stage_hash,
                "snapshot or stage manifest changed during inventory")
        # Publish with no-replace semantics only after a complete write.
        prepared = Path(tmp) / "inventory.json"
        with prepared.open("xb") as out:
            out.write(payload)
        os.link(prepared, dest)
    return hashlib.sha256(payload).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--snapshot", type=Path, required=True, help="explicit closed, standalone .vcobj copy")
    p.add_argument("--stage", type=Path, required=True, help="verified staged directory")
    p.add_argument("--namespace", required=True)
    p.add_argument("--output", type=Path, required=True, help="new private JSON outside the stage. For WSL CLI exports use a native Linux parent")
    p.add_argument("--reader", choices=["cli","schema22"],default="cli",
                   help="cli adds a check with vc_object_export, schema22 only reads the snapshot")
    p.add_argument("--expect-sha256", help="expected lowercase SHA-256 of the closed snapshot")
    args = p.parse_args()
    try:
        print(inventory(args.snapshot, args.stage, args.namespace, args.output, args.expect_sha256, args.reader))
    except (OSError, sqlite3.Error, ValueError, RuntimeError, ImportError, KeyError, TypeError, OverflowError) as e:
        p.exit(1, f"inventory failed: {e}\n")


if __name__ == "__main__":
    main()
