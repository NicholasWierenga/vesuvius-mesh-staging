"""Optional native byte check for the closed, disposable benchmark stores."""

import argparse
import csv
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import uuid

import numpy as np
import tifffile
from vc_object_store.locations import open_store

from native_staging import experiment, check


def read_payloads(db, originals, arm):
    wal = Path(str(db) + "-wal")
    check(
        not wal.exists() or not wal.stat().st_size,
        "Expected a fully closed scratch database",
    )
    with closing(
        sqlite3.connect(db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as con:
        items = con.execute(
            "SELECT name,uuid,storage_ref FROM objects WHERE kind='surface' ORDER BY name"
        ).fetchall()
    check(len(items) == (1 if arm == "original" else 37), "Surface count changed")
    rows = []
    with open_store(str(db), read_only=True) as store:
        for name, raw, ref in items:
            folder = originals / (name + ".tifxyz")
            check(
                folder.is_dir() and folder.resolve().parent == originals.resolve(),
                "Unknown surface name",
            )
            uid = str(uuid.UUID(bytes=raw))
            check(
                store.current_geometry(uid)["uuid"] == ref, "Geometry revision mismatch"
            )
            actual = store.read_geometry_array(ref, "points")
            grid = np.stack(
                [
                    tifffile.imread(folder / (axis + ".tif"), maxworkers=1)
                    for axis in "xyz"
                ],
                axis=-1,
            )
            check(
                grid.ndim == 3 and grid.dtype.kind == "f" and grid.dtype.itemsize == 4,
                "Expected float32",
            )
            check(
                grid.astype("<f4", copy=False).tobytes() == actual,
                "Stored XYZ values changed",
            )
            rows.append(
                dict(
                    arm=arm,
                    folder=folder.name,
                    object_id=uid,
                    rows=grid.shape[0],
                    cols=grid.shape[1],
                    xyz_sha256=hashlib.sha256(actual).hexdigest(),
                )
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if (
        args.out.exists()
        or not args.out.parent.is_dir()
        or args.out.resolve().is_relative_to(args.originals.resolve())
    ):
        parser.error("Use an unused output path outside the source folder")
    with tempfile.TemporaryDirectory(
        prefix="check-payloads-", dir=args.out.resolve().parent
    ) as tmp:
        root = Path(tmp)
        experiment(args.originals.resolve(), root)
        records = [
            r
            for arm in ("original", "staged")
            for r in read_payloads(root / (arm + ".vcobj"), args.originals, arm)
        ]
    with args.out.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(records)
    print("Original import retained", records[0]["folder"])
    print("Verified all 37 staged surface payloads against the original XYZ bytes.")


if __name__ == "__main__":
    main()
