"""Independent export check for the one opt-in PHerc. 139 synthetic mark fixture.

The caller authenticates the inventory, ancestry and original w025 identity.
This module neither discovers an owner by filename nor opens a store itself.
It requires the earlier positive channel evidence even on a fresh re-export.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

import numpy as np
import tifffile


SHAPE = (354, 331)
MARK_SHA256 = "68d2ac436d9832a7c4e6e1df8d9453bb27767e8a6ad068ab317116b106660f30"
VOLUME = "20250728140407"
NAMESPACE = "92f90373-5de6-48f0-860d-a5b35027df1a"
DERIVATION = {"name": "patch:output_tifxyz", "namespace": NAMESPACE}
OWNER = str(uuid5(UUID(NAMESPACE), DERIVATION["name"]))


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _file(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    _require(kind(info.st_mode) and not (getattr(info, "st_file_attributes", 0)
             & stat.FILE_ATTRIBUTE_REPARSE_POINT), "expected an ordinary local path")
    return info


def _plane(path, dtype):
    _file(path)
    with tifffile.TiffFile(path) as tif:
        _require(len(tif.pages) == 1, "expected one TIFF page")
        page = tif.pages[0]
        _require(page.shape == SHAPE and page.axes == "YX" and page.samplesperpixel == 1
                 and page.dtype == np.dtype(dtype) and page.bitspersample == 8*np.dtype(dtype).itemsize
                 and int(page.tags.valueof("Orientation", 1)) == 1 and int(page.photometric) == 1,
                 "unexpected plane shape, orientation or sample type")
        return page.asarray(maxworkers=1)


def _unique(items):
    result = dict(items)
    _require(len(result) == len(items), "duplicate export metadata key")
    return result


def _owner(obj):
    """Require the pinned owner and its actual positive prior channel receipt."""
    _require(isinstance(obj, dict) and obj.get("uuid") == OWNER and obj.get("kind") == "surface"
             and obj.get("retired") is False, "expected the active legacy surface")
    record, arrays = obj.get("record"), obj.get("arrays")
    _require(isinstance(record, dict) and record.get("uuid") == OWNER and
             record.get("tags", []) == [] and isinstance(record.get("name"), str),
             "inconsistent stored object record")
    _require(isinstance(arrays, dict) and set(arrays) == {"points", "mark"},
             "positive prior points and mark receipt required")
    for name, dtype, dims, size in (("points", "<f4", [*SHAPE, 3], 12),
                                    ("mark", "|u1", list(SHAPE), 1)):
        entry = arrays[name]
        _require(isinstance(entry, dict) and entry.get("dtype") == dtype
                 and entry.get("shape") == dims and all(type(n) is int for n in entry["shape"])
                 and type(entry.get("byte_length")) is int
                 and entry["byte_length"] == size * SHAPE[0] * SHAPE[1]
                 and isinstance(entry.get("sha256"), str) and len(entry["sha256"]) == 64,
                 f"invalid prior {name} descriptor")
    _require(arrays["mark"]["sha256"] == MARK_SHA256, "prior mark is not the approved fixture")
    coord = obj.get("coordinates")
    _require(coord == {"volume_uuid": VOLUME, "scale_factor": 1}
             and type(coord["scale_factor"]) in (int, float), "wrong prior coordinate frame")
    attr = obj.get("geometry_attributes")
    scale = attr.get("scale") if isinstance(attr, dict) else None
    _require(isinstance(scale, list) and len(scale) == 2 and
             all(type(v) in (float, int) and np.isfinite(v) and v > 0 for v in scale),
             "invalid prior XY scale")
    return record, arrays, scale


def _fixture(path):
    mark = _plane(Path(path), "u1")
    _require(sha256(mark).hexdigest() == MARK_SHA256, "unapproved decoded synthetic fixture")
    return mark


def verify_mark_export(folder, obj, fixture):
    """Compare a default native export with an authenticated receipt and test TIFF."""
    record, arrays, scale = _owner(obj)
    expected = _fixture(fixture)
    folder = Path(folder)
    _file(folder, directory=True)
    _require({p.name for p in folder.iterdir()} == {"meta.json", "x.tif", "y.tif", "z.tif", "mark.tif"},
             "expected exactly XYZ and the mark channel")
    _file(folder/"meta.json")
    meta = json.loads((folder/"meta.json").read_bytes(), object_pairs_hook=_unique)
    fields = {"bbox", "coordinates", "format", "name", "scale", "tiff_dimensions",
              "type", "uuid", "uuid_derivation"}
    _require(isinstance(meta, dict) and set(meta) in (fields, fields | {"tags"})
             and meta.get("uuid") == obj["uuid"]
             and meta.get("uuid_derivation") == DERIVATION and meta.get("type") == "seg"
             and meta.get("format") == "tifxyz" and meta.get("name") == record["name"]
             and meta.get("tags", []) == [], "exported surface identity or labels differ")
    _require(meta.get("coordinates") == obj["coordinates"]
             and type(meta["coordinates"]["scale_factor"]) in (float, int)
             and meta.get("scale") == scale and meta.get("tiff_dimensions") == list(SHAPE[::-1]),
             "export frame, dimensions or XY scale differ")
    points = np.stack([_plane(folder/(axis+".tif"), "f4") for axis in "xyz"], axis=2, dtype="<f4")
    xyz_sha = sha256(points.tobytes(order="C")).hexdigest()
    _require(xyz_sha == arrays["points"]["sha256"], "ordered XYZ bytes differ from the receipt")
    valid = np.isfinite(points).all(axis=2) & (points != -1).all(axis=2) & (points[..., 2] > 0)
    _require(valid.any() and (points[~valid] == -1).all(), "invalid stored XYZ normalization")
    xyz = points[valid]
    _require(meta.get("bbox") == [xyz.min(axis=0).tolist(), xyz.max(axis=0).tolist()],
             "export bounds differ from the ordered point array")
    mark = _plane(folder/"mark.tif", "u1")
    counts = np.bincount(mark.ravel(), minlength=256)
    _require(counts[0] == mark.size - 41 and (counts[1:42] == 1).all()
             and not counts[42:].any(), "unexpected synthetic mark counts")
    _require(not (mark[~valid] != 0).any() and np.array_equal(mark != 0, expected != 0),
             "marked positions or validity differ")
    digest = sha256(mark).hexdigest()
    _require(np.array_equal(mark, expected) and digest == arrays["mark"]["sha256"],
             "decoded mark values differ from the prior receipt")
    return {"mark_sha256": digest, "ordered_xyz_sha256": xyz_sha,
            "shape_yx": list(SHAPE), "mark_nonzero": int(np.count_nonzero(mark))}


def export_owner(replica, obj, fixture, temp):
    """Export one pinned surface version from a private, closed replica only."""
    record, _, _ = _owner(obj)
    _fixture(fixture)
    ref = obj.get("reference")
    _require(isinstance(ref, dict) and ref.get("object") == obj["uuid"]
             and type(ref.get("version")) is int and 0 < ref["version"] < 2**63
             and ref["version"] == record.get("version"), "missing exact object version")
    for key, field in (("store", "version_store"), ("generation", "version_generation")):
        value = ref.get(key)
        _require(isinstance(value, str) and value == record.get(field) and str(UUID(value)) == value,
                 "inconsistent prior owner or generation")
    replica, temp = Path(replica), Path(temp)
    _file(temp, directory=True)
    _require(_file(replica).st_nlink == 1 and replica.resolve(strict=True).parent == temp.resolve(strict=True),
             "expected an independent private replica in the temporary directory")
    command = shutil.which("vc_object_export")
    _require(command, "vc_object_export is required for the independent channel check")
    with TemporaryDirectory(prefix=".marked-export-", dir=temp.resolve()) as work:
        out = Path(work)/"surface.tifxyz"
        args = [command, "--db", str(replica.resolve()), "--uuid", obj["uuid"],
                "--store", ref["store"], "--generation", ref["generation"],
                "--version", str(ref["version"]), "--output", str(out)]
        try:
            run = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=180)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("could not run the pinned surface export") from exc
        _require(run.returncode == 0, "native surface export failed")
        line = f"Exported version {ref['version']} (generation {ref['generation']}) to "
        _require(any(s.startswith(line) for s in run.stdout.splitlines()), "exporter did not confirm version")
        return verify_mark_export(out, obj, fixture)
