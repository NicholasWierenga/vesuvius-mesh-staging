"""Cross-check surface heads via Villa 54e1f07 vc_object_export, one at a time.

Only for a disposable closed replica inside the caller's private temp directory.
The exporter normalizes invalid XYZ triples to (-1,-1,-1) even in default mode.
This check fails on any resulting byte difference. It does not cover graph data.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _check_files(path, obj):
    import numpy as np
    import tifffile

    expected = {"meta.json", "x.tif", "y.tif", "z.tif"}
    _require({p.name for p in path.iterdir()} == expected, "unexpected export files or channels")
    meta = json.loads((path / "meta.json").read_bytes())
    record, arrays = obj["record"], obj["arrays"]
    _require(set(arrays) == {"points"}, "only bare XYZ surfaces are supported")
    points = arrays["points"]
    h, w, d = points["shape"]
    _require(points["dtype"] == "<f4" and d == 3 and h > 0 and w > 0
             and h * w <= 2_000_000 and points["byte_length"] == 12*h*w, "unexpected grid")
    _require(meta["uuid"] == obj["uuid"] and meta["name"] == record["name"]
             and meta.get("tags", []) == record.get("tags", []) == []
             and meta["type"] == "seg" and meta["format"] == "tifxyz"
             and meta["tiff_dimensions"] == [w, h], "export identity or labels differ")
    _require(meta["coordinates"] == obj["coordinates"]
             and meta["scale"] == obj["geometry_attributes"]["scale"], "export frame or scale differs")
    xyz = np.empty((h, w, 3), dtype="<f4")
    for i, axis in enumerate("xyz"):
        with tifffile.TiffFile(path / (axis + ".tif")) as tf:
            _require(len(tf.pages) == 1, "expected one page per XYZ plane")
            page = tf.pages[0]
            _require(page.shape == (h, w) and page.dtype.kind == "f" and page.dtype.itemsize == 4,
                     "expected one 2D float32 plane per axis")
            xyz[:, :, i] = page.asarray(maxworkers=1)
    _require(hashlib.sha256(xyz).hexdigest() == points["sha256"],
             "exported XYZ bytes differ from inventory, possibly invalid-point normalization")


def check_export(replica, objects, temp):
    """Export current active surfaces only. Return the number checked, including zero."""
    command = shutil.which("vc_object_export")
    _require(command, "vc_object_export missing from PATH, cannot corroborate surface geometry")
    replica, temp = Path(replica), Path(temp).resolve(strict=True)
    _require(not replica.is_symlink() and replica.is_file() and replica.stat().st_nlink == 1
             and replica.resolve(strict=True).parent == temp, "expected a private temporary replica")
    entries = objects.values() if isinstance(objects, dict) else objects
    checked = 0
    for obj in entries:
        if obj["kind"] != "surface":
            continue
        with TemporaryDirectory(dir=temp, prefix=".surface-export-") as work:
            out = Path(work) / "surface.tifxyz"
            # Current heads of the same closed copy. Never enable --valid-only or --overwrite.
            args = [command, "--db", str(replica), "--uuid", obj["uuid"], "--output", str(out)]
            try:
                run = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=180)
            except (subprocess.TimeoutExpired, OSError) as exc:
                raise ValueError(f"vc_object_export could not run: {exc}") from exc
            if run.returncode:
                detail = (run.stderr or run.stdout).strip()[-1200:]
                raise ValueError(f"vc_object_export exited {run.returncode}: {detail}. "
                                 "On WSL use a native Linux output parent for atomic rename, "
                                 "outside /mnt/c. Keep the source and existing store untouched.")
            _check_files(out, obj)
        checked += 1
    return checked
