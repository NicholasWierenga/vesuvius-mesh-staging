"""Read-only comparison of named, level-0 Villa 54e1f07 surface exports.

The caller authenticates the source, the inventory and version pins. Supply the
ordinary raw tifxyz folder as original_dir. Only an explicitly trusted synthetic
uint8 mark can be admitted, with a separate prior witness and independent digest.
Run on quiescent local files. No stores are opened or modified.
"""
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import stat
import unicodedata
from uuid import UUID, RFC_4122, uuid5

import numpy as np
import tifffile


_BASE = {"type", "format", "scale", "uuid"}
_EXPORTED = _BASE | {"name", "bbox", "coordinates", "tiff_dimensions"}
_FILES = {"x.tif", "y.tif", "z.tif", "meta.json"}


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _uuid(value):
    _require(isinstance(value, str), "expected canonical UUID text")
    parsed = UUID(value)
    _require(parsed.variant == RFC_4122 and str(parsed) == value, "expected lowercase RFC UUID")
    return parsed


def _keys(items):
    d = dict(items)
    _require(len(d) == len(items), "duplicate metadata field")
    return d


def _ordinary(path, directory):
    info = path.lstat()
    mode = stat.S_ISDIR if directory else stat.S_ISREG
    _require(mode(info.st_mode) and not (getattr(info, "st_file_attributes", 0)
             & stat.FILE_ATTRIBUTE_REPARSE_POINT), "links or special files are unsupported")
    _require(directory or info.st_nlink == 1, "independent local copies required")
    return info.st_dev, info.st_ino


def _folder(path, marked, seen):
    root = Path.cwd()/path
    for parent in reversed(root.parents):
        _ordinary(parent, True)
    identity = _ordinary(root, True)
    _require(identity not in seen, "aliased input directories")
    seen.add(identity)
    expected = _FILES | ({"mark.tif"} if marked else set())
    _require({p.name for p in root.iterdir()} == expected, "missing files or unconfirmed channels")
    for name in expected:
        _ordinary(root/name, False)
    return root


def _numbers(values, count):
    return (isinstance(values, list) and len(values) == count and
            all(type(x) in (int, float) and math.isfinite(x) for x in values))


def _metadata(root, owner, volume, native):
    path = root/"meta.json"
    _require(path.stat().st_size <= 65536, "unexpectedly large metadata")
    d = json.loads(path.read_bytes(), object_pairs_hook=_keys)
    allowed = _EXPORTED | {"tags", "uuid_derivation"}
    allowed.add("segment_ink_source_uuid")
    if "segment_ink_source_uuid" in d:
        _require(d["segment_ink_source_uuid"] == "output_tifxyz" and "uuid_derivation" not in d,
                 "unsupported or ambiguous segment origin")
    needed = _EXPORTED if native else _BASE
    _require(isinstance(d, dict) and needed <= set(d) <= allowed, "unsupported metadata or missing keys")
    _require(d["type"] == "seg" and d["format"] == "tifxyz" and d.get("tags", []) == [],
             "unsupported surface type or labels")
    _require(_numbers(d["scale"], 2) and min(d["scale"]) > 0, "expected two positive scales")
    if "bbox" in d:
        b = d["bbox"]
        _require(isinstance(b, list) and len(b) == 2 and all(_numbers(a, 3) for a in b)
                 and all(lo <= hi for lo, hi in zip(*b)), "invalid bounds")
    if "name" in d:
        _require(isinstance(d["name"], str) and d["name"].strip() and d["name"].isprintable(),
                 "invalid object name")
    if "coordinates" in d:
        frame = d["coordinates"]
        _require(frame == {"volume_uuid": volume, "scale_factor": 1}
                 and type(frame["scale_factor"]) in (int, float), "unconfirmed level-zero frame")
    if not native:
        _require(d.get("name", root.stem) == root.stem, "source title overrides its literal folder")
        normalized = unicodedata.normalize("NFKC", root.name).casefold()
        hints = re.findall(r"-on-([0-9]{14})(?=$|[-_.])", normalized)
        _require(normalized.count("-on-") == len(hints) <= 1, "conflicting frame markers")
        _require(all(h == volume for h in hints), "source folder conflicts with volume")
    key = d["uuid"]
    if key != owner:
        # The caller separately approves any legacy placeholder. A different
        # canonical identity must not be relabeled as a generic placeholder.
        _require(not native and isinstance(key, str) and
                 re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", key)
                 and not re.fullmatch(r"[A-Fa-f0-9]{32}", key.replace("-", ""))
                 and not re.fullmatch(r".{8}-.{4}-.{4}-.{4}-.{12}", key),
                 "surface identity mismatch")
    if "uuid_derivation" in d:
        entry = d["uuid_derivation"]
        _require(key == owner and isinstance(entry, dict) and set(entry) == {"namespace", "name"}
                 and isinstance(entry["name"], str) and entry["name"].startswith("patch:")
                 and len(entry["name"]) > 6 and entry["name"].isprintable()
                 and str(uuid5(_uuid(entry["namespace"]), entry["name"])) == owner,
                 "unconfirmed UUID derivation")
    with np.errstate(over="ignore", under="ignore"):
        scale = np.asarray(d["scale"], dtype="<f4")
    _require((np.isfinite(scale) & (scale > 0)).all(), "scale outside float32 range")
    d["scale"] = scale.tolist()
    return d


def _plane(path, kind, shape=None):
    with tifffile.TiffFile(path) as tf:
        _require(len(tf.pages) == 1, "expected one TIFF page")
        p = tf.pages[0]
        _require(not p.subifds and p.axes == "YX" and p.samplesperpixel == 1
                 and p.dtype == np.dtype(kind) and int(p.photometric) == 1
                 and p.bitspersample == 8*np.dtype(kind).itemsize
                 and int(p.tags.valueof("Orientation", 1)) == 1
                 and 0 < math.prod(p.shape) <= 2_000_000
                 and (shape is None or p.shape == shape), "unexpected TIFF type, shape or layout")
        return p.asarray(maxworkers=1)


def _surface(root, owner, volume, native, pin):
    d = _metadata(root, owner, volume, native)
    x = _plane(root/"x.tif", "f4")
    xyz = np.stack([x] + [_plane(root/(k+".tif"), "f4", x.shape) for k in "yz"],
                   axis=2, dtype="<f4")
    if "tiff_dimensions" in d:
        size = d["tiff_dimensions"]
        _require(size == list(x.shape[::-1]) and all(type(v) is int for v in size),
                 "wrong TIFF dimensions in metadata")
    valid = (xyz[..., :2] >= 0).all(axis=2) & (xyz[..., 2] > 0)
    _require(valid.any() and np.isfinite(xyz).all() and (xyz[~valid] == -1).all(),
             "expected nonnegative XY, positive Z or full missing triples")
    points = xyz[valid]
    if native or "bbox" in d:
        _require(d["bbox"] == [points.min(axis=0).tolist(), points.max(axis=0).tolist()],
                 "export bounds disagree with coordinates")
    points[points == 0] = 0
    order = np.lexsort((points[:, 2], points[:, 1], points[:, 0]))
    sig = dict(shape_yx=list(x.shape), scale=d["scale"],
               ordered_xyz_sha256=sha256(xyz.tobytes(order="C")).hexdigest(),
               geometry_sha256=sha256(points[order].tobytes(order="C")).hexdigest())
    marks = None
    if pin is not None:
        marks = _plane(root/"mark.tif", "u1", x.shape)
        _require(sha256(marks.tobytes(order="C")).hexdigest() == pin, "wrong mark digest")
        _require(marks.any() and not marks[~valid].any(), "empty or off-surface synthetic mark")
    return d, sig, marks


def compare_export(export_dir, original_dir, *, expected_uuid, volume_uuid,
                   synthetic_witness=None, mark_sha256=None):
    """Check a single named export against one approved original, without mutation.

    A synthetic mark requires an independently pinned decoded SHA-256 and
    either a prior full native export under that identity, or the exact
    mark.tif path in an earlier, independently authenticated staged surface.
    The staged original in the latter case must already carry expected_uuid.
    Reject aliases, masks, changed ordering and unconfirmed metadata. The caller
    must also exclude duplicate geometry across different candidate folders.
    """
    _uuid(expected_uuid)
    _require(isinstance(volume_uuid, str) and re.fullmatch("[0-9]{14}", volume_uuid),
             "expected explicit 14-digit volume ID")
    marked = synthetic_witness is not None
    _require((not marked and mark_sha256 is None) or
             (marked and isinstance(mark_sha256, str) and re.fullmatch("[0-9a-f]{64}", mark_sha256)),
             "synthetic marks require a witness and independent decoded SHA-256")
    seen = set()
    prior_file = marked and Path(synthetic_witness).is_file()
    original = _folder(original_dir, prior_file, seen)
    export = _folder(export_dir, marked, seen)
    if prior_file:
        witness = Path.cwd()/synthetic_witness
        for parent in reversed(witness.parents):
            _ordinary(parent, True)
        _ordinary(witness, False)
        _require(witness.name == "mark.tif" and witness.samefile(original/"mark.tif"),
                 "mark witness must belong to the original staged folder")
    source, geom, prior_values = _surface(original, expected_uuid, volume_uuid, False,
                                          mark_sha256 if prior_file else None)
    if prior_file:
        _require(source["uuid"] == expected_uuid, "marked staged owner was not canonical")
    meta, sig, values = _surface(export, expected_uuid, volume_uuid, True, mark_sha256)
    # The stored spatial index rounds to float32, while the native geometry
    # descriptor and exported JSON retain higher precision. Require both.
    original_scale = json.loads((original/"meta.json").read_bytes(), object_pairs_hook=_keys)["scale"]
    exported_scale = json.loads((export/"meta.json").read_bytes(), object_pairs_hook=_keys)["scale"]
    _require(original_scale == exported_scale and geom == sig, "ordered grid, shape or XY scale changed")
    if source["uuid"] != expected_uuid and "uuid_derivation" in meta:
        names = {"patch:"+source["uuid"], "patch:"+original.name}
        _require(meta["uuid_derivation"]["name"] in names, "unrelated native derivation")
    _require(meta.get("segment_ink_source_uuid") == source.get("segment_ink_source_uuid"),
             "registered segment origin differs from export")
    for name in ("name", "uuid_derivation"):
        if name in source:
            _require(meta.get(name) == source[name], "source identity metadata changed")
    if prior_file:
        _require(np.array_equal(prior_values, values), "staged mark samples changed")
    elif marked:
        prior = _folder(synthetic_witness, True, seen)
        old, old_sig, old_values = _surface(prior, expected_uuid, volume_uuid, True, mark_sha256)
        _require(old == meta and old_sig == sig and np.array_equal(old_values, values),
                 "prior marked export does not match the named export")
    return dict(uuid=expected_uuid, name=meta["name"], volume_uuid=volume_uuid,
                uuid_derivation=meta.get("uuid_derivation"), **sig,
                mark_sha256=mark_sha256, mark_nonzero=int(np.count_nonzero(values)) if marked else 0)
