"""Exact surface comparisons for Villa 54e1f07 local tifxyz ingestion.

Use untransformed geometry arrays, before applying validity. Metadata and
volume identity are separate caller checks. A sorted point fingerprint can
exclude a duplicate, but by itself cannot identify an ordered surface.
"""
from collections.abc import Mapping
import hashlib
import json
from pathlib import Path

import numpy as np
import tifffile


_CHANNEL_TYPES = {"u1", "u2", "u8", "i4", "i8", "f4", "f8"}
_BAND_TYPES = {"u1", "u2", "u4", "i1", "i2", "i4", "f4", "f8"}
_RESERVED = {"x", "y", "z", "points", "valid", "mask"}


def _sha(array):
    return hashlib.sha256(np.ascontiguousarray(array)).hexdigest()


def _scale(scale):
    a = np.asarray(scale)
    if a.shape != (2,) or a.dtype.kind not in "iuf" or any(isinstance(v, (bool, np.bool_)) for v in scale):
        raise ValueError("Expected two numeric surface scales")
    with np.errstate(over="ignore"):
        a = a.astype("<f4")
    if not (np.isfinite(a) & (a > 0)).all():
        raise ValueError("Expected positive finite float32 surface scales")
    return a.tolist()


def _channel(name, data, shape):
    if not isinstance(name, str) or not name or name in _RESERVED - {"valid"}:
        raise ValueError(f"Invalid surface channel name {name!r}")
    a = np.asarray(data)
    dtype = a.dtype.newbyteorder("<")
    if dtype.str[1:] not in _CHANNEL_TYPES:
        raise ValueError(f"Unsupported surface channel dtype {name}: {a.dtype}")
    if (a.ndim not in (2, 3) or min(a.shape) < 1 or
            any(n % size for n, size in zip(a.shape[:2], shape))):
        raise ValueError(f"Channel must be an integer multiple of the grid: {name}")
    if name == "valid" and (a.shape != shape or dtype.str != "|u1"):
        raise ValueError("Expected a grid-sized uint8 valid array")
    return {"dtype": dtype.str, "shape": list(a.shape), "sha256": _sha(a.astype(dtype, copy=False))}


def _signature(points, scale, channels, *, imported):
    a = np.asarray(points)
    if a.ndim != 3 or a.shape[2] != 3 or min(a.shape) < 1:
        raise ValueError("Expected nonempty XYZ points shaped [rows, columns, 3]")
    if imported and (a.dtype.kind != "f" or a.dtype.itemsize not in (4, 8)):
        raise ValueError("Expected stored float32 XYZ grid or exact widening")
    with np.errstate(over="ignore"):
        xyz = np.asarray(a, dtype="<f4", order="C")
    # vc_object_store/src/spatial/SurfaceGrid.cpp: cast to float32 FIRST.
    # Any finite negative XY other than -1 is legal. Missing points are full
    # sentinel triplets, regardless of what made the source sample invalid.
    good = np.isfinite(xyz).all(axis=2) & (xyz != -1).all(axis=2) & (xyz[..., 2] > 0)
    if not good.any():
        raise ValueError("No valid surface coordinates")
    if imported:
        if (a.dtype.itemsize == 8 and not np.array_equal(a, xyz)) or not (xyz[~good] == -1).all():
            raise ValueError("Expected canonical untransformed stored XYZ points")
    elif not good.all():
        xyz = xyz.copy()
        xyz[~good] = -1
    # Auxiliary masks never truncate or replace samples in the stored points.
    valid = xyz[good]
    valid[valid == 0] = 0.  # signed zeros compare equal only in the alias check
    index = np.lexsort((valid[:, 2], valid[:, 1], valid[:, 0]))
    return {
        "ordered_xyz_sha256": _sha(xyz),
        "geometry_sha256": _sha(valid[index]),
        "shape_yx": list(xyz.shape[:2]),
        "scale": _scale(scale),
        "channels": {k: _channel(k, value, xyz.shape[:2]) for k, value in channels},
    }


def stored_signature(points, scale, channels=None):
    """Pass the raw canonical points and every other named array, including valid.

    An absent mask differs from an explicit all-valid mask. Pass the scale in
    the same axis order as meta.json. Points already in a transformed view or
    filtered by a mask are not suitable for this comparison.
    """
    if channels is None:
        channels = {}
    if not isinstance(channels, Mapping):
        raise ValueError("Expected channel name to array mapping")
    return _signature(points, scale, channels.items(), imported=True)


def _read(path, *, band=False):
    """Read scalar bands from page zero, or a strict interleaved channel."""
    with tifffile.TiffFile(path) as tif:
        page = tif.pages[0]
        if page.imagedepth != 1 or int(page.photometric) not in (0, 1, 2):
            raise ValueError(f"Unsupported TIFF layout: {path.name}")
        if not band and (len(tif.pages) != 1 or int(page.tags.valueof("Orientation", 1)) != 1):
            raise ValueError(f"Expected one top-left channel page: {path.name}")
        allowed = _BAND_TYPES if band else _CHANNEL_TYPES
        if (page.dtype is None or page.dtype.str[1:] not in allowed or
                page.bitspersample != page.dtype.itemsize * 8):
            raise ValueError(f"Unsupported TIFF samples: {path.name}")
        data = page.asarray(maxworkers=1)
        if int(page.planarconfig) == 2 and data.ndim == 3:
            data = np.moveaxis(data, 0, -1)
        shape = (page.imagelength, page.imagewidth)
        if data.shape[:2] != shape or data.ndim not in (2, 3):
            raise ValueError(f"Unexpected TIFF array axes: {path.name}")
        if data.ndim == 3 and (band or data.shape[2] == 1):
            data = data[..., 0]
        return data


def _mask(mask, shape):
    rows, cols = shape
    h, w = mask.shape
    if h < rows or w < cols or h % rows or w % cols:
        raise ValueError("Mask dimensions must be whole multiples of the XYZ grid")
    # TypedGeometry.cpp validityFromMask: every sample in the block must pass.
    keep = (mask >= 255).reshape(rows, h//rows, cols, w//cols).all(axis=(1, 3))
    return keep.astype("uint8") * np.uint8(255)


def _sidecars(files, shape):
    if "mask.tif" in files:
        yield "valid", _mask(_read(files["mask.tif"], band=True), shape)
    names = set()
    for filename, path in sorted(files.items()):
        if path.suffix not in {".tif", ".tiff"} or filename in {"x.tif", "y.tif", "z.tif", "mask.tif"}:
            continue
        name = path.stem
        if name in _RESERVED or name in names:
            raise ValueError(f"Duplicate or reserved surface channel: {filename}")
        names.add(name)
        yield name, _read(path)


def local_signature(folder):
    """Fingerprint one already-vetted, quiescent local tifxyz directory."""
    folder = Path(folder)
    if (folder/".vc-save-rollback").exists():
        raise ValueError("Incomplete surface save")
    files = {p.name: p for p in folder.iterdir()}
    if any(p.is_symlink() or not p.is_file() for p in files.values()):
        raise ValueError("Expected direct regular files in a surface folder")
    if not {"x.tif", "y.tif", "z.tif", "meta.json"}.issubset(files):
        raise ValueError("Incomplete tifxyz source")
    metadata = json.loads(files["meta.json"].read_bytes())
    if not isinstance(metadata, dict) or not isinstance(metadata.get("scale"), list):
        raise ValueError("Missing surface scale")
    # Float64 intermediate follows band() before the native Vec3f cast.
    planes = [_read(files[axis+".tif"], band=True) for axis in "xyz"]
    xyz = np.stack(planes, axis=-1, dtype="<f4")
    return _signature(xyz, metadata["scale"], _sidecars(files, xyz.shape[:2]), imported=False)


def classify(stored, candidates):
    """Return a diagnostic only, never an instruction to change a store."""
    hits = sorted(name for name, sig in candidates.items()
                  if sig["geometry_sha256"] == stored["geometry_sha256"])
    if not hits:
        status = "unmatched"
    elif len(hits) > 1:
        status = "ambiguous"
    elif candidates[hits[0]] == stored:
        status = "exact"
    elif any(candidates[hits[0]][k] != stored[k] for k in ("shape_yx", "ordered_xyz_sha256")):
        status = "ambiguous"
    else:
        status = "changed"
    return {"status": status, "matches": hits}
