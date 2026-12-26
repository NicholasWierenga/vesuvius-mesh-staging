"""Create a complete native export bundle from a closed, disposable local copy.

Accept only surface-only Villa 54e1f07 CLI imports. No live or GUI stores.
The native exporter runs on a separate temporary replica. Output is private.
"""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
import stage_tifxyz as stage
from . import exact_coverage as coverage
from . import surface_witness as witness
from .common import (approved_mark, check_file, checked_bundle, hashes, independent, pin,
                     publish, require, write_new)


def check_tiles(array, descriptor):
    """Compare decoded native exports to the ordered, independently checked storage tiles."""
    require(list(array.shape) == descriptor["shape"] and array.dtype.str == descriptor["dtype"],
            "native export differs in type or dimensions")
    chunks = [stage.sha(array[y:y+128, x:x+128].tobytes(order="C"))
              for y in range(0, array.shape[0], 128) for x in range(0, array.shape[1], 128)]
    require(chunks == descriptor["chunks"], "export does not reproduce stored tiles")


def check_export(folder, obj, mark_sha):
    uid = obj["uuid"]
    volume = obj["coordinates"]["volume_uuid"]
    root = witness._folder(folder, bool(mark_sha), set())
    meta, sig, marks = witness._surface(root, uid, volume, True, mark_sha)
    require(meta["name"] == obj["name"] and meta["coordinates"] == obj["coordinates"]
            and meta.get("uuid_derivation") == obj["source"].get("uuid_derivation")
            and meta.get("segment_ink_source_uuid") == obj["source"].get("segment_ink_source_uuid")
            and stage.parse((root/"meta.json").read_bytes())["scale"] == obj["geometry_manifest"]["attributes"]["scale"]
            and sig["scale"] == obj["record"]["surface"]["scale"], "export identity or scale changed")
    xyz = np.stack([witness._plane(folder/(k+".tif"), "f4") for k in "xyz"], axis=-1, dtype="<f4")
    arrays = obj["geometry_manifest"]["arrays"]
    check_tiles(xyz, arrays["points"])
    if mark_sha:
        check_tiles(marks, arrays["mark"])
    obj.update(export_files=hashes(root), signature=sig, mark_sha256=mark_sha)


def snapshot(path, sha):
    guard = coverage._stat(path)
    require(stage.file_hash(path) == pin(sha) and coverage._stat(path) == guard, "closed copy changed")
    return guard


def capture(copy, output, *, snapshot_sha256, mark_owner=None, mark_sha256=None):
    approved_mark(mark_owner, mark_sha256)
    source, dest = check_file(copy), stage.checked_path(output, new=True)
    independent(source, dest)
    require(all(str(dest).casefold() != (str(source)+suffix).casefold()
                for suffix in ("-wal", "-journal", "-shm", "-owner")), "output is a database sidecar")
    initial = snapshot(source, snapshot_sha256)
    binary = shutil.which("vc_object_export")
    require(binary, "place trusted Villa 54e1f07 vc_object_export on PATH")
    with tempfile.TemporaryDirectory(prefix=".surface-capture-", dir=dest.parent) as tmp:
        replica, tree = Path(tmp)/"replica.vcobj", Path(tmp)/"exports"
        with source.open("rb") as src, replica.open("xb") as out:
            shutil.copyfileobj(src, out, length=1024*1024)
        report = coverage.verify_exact_coverage(replica)
        require(report["snapshot_sha256"] == snapshot_sha256, "wrong replica")
        report["format"] = "surface-v1-villa-54e1f07"
        objects = report["objects"]
        marked = [r["uuid"] for r in objects if r["channels"]]
        require(marked == ([] if mark_owner is None else [mark_owner]), "unconfirmed channel owner or count")
        tree.mkdir()
        for row in objects:
            uid = row["uuid"]
            ref = row["reference"]
            folder = tree/(uid+".tifxyz")
            command = [binary, "--db", str(replica), "--uuid", uid, "--store", ref["store"],
                       "--generation", ref["generation"], "--version", "1", "--output", str(folder)]
            r = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=180)
            expected = "Exported version 1 (generation "+ref["generation"]+") to "
            require(r.returncode == 0 and any(s.startswith(expected) for s in r.stdout.splitlines()),
                    "unconfirmed native export for "+uid+". Use native Linux storage outside /mnt/c")
            check_export(folder, row, mark_sha256 if uid == mark_owner else None)
        raw = stage.manifest_bytes(report)
        write_new(tree/"capture.json", raw)
        digest = stage.sha(raw)
        checked_bundle(tree, digest, snapshot_sha256)
        require(stage.file_hash(replica) == snapshot_sha256 and snapshot(source, snapshot_sha256) == initial,
                "snapshot changed during export")
        publish(tree, dest)
    return digest


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("copy", type=Path, help="independent, closed, complete single-file scratch snapshot")
    p.add_argument("output", type=Path, help="new private folder on native Linux storage")
    p.add_argument("--snapshot-sha256", required=True)
    p.add_argument("--mark-owner")
    p.add_argument("--mark-sha256", help="trusted SHA-256 of decoded synthetic uint8 pixels")
    try:
        print(capture(**vars(p.parse_args())))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, subprocess.TimeoutExpired) as e:
        p.exit(1, f"Capture refused. {e}\n")


if __name__ == "__main__":
    main()

