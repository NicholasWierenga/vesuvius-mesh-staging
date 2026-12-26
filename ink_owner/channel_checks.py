"""Read-only channel check for the PHerc. 841 w00 synthetic import fixture.

Only verified local directories, an authenticated file inventory, explicit
decoded-image pins and the already audited native array manifest are inputs.
No store, model, visualisation or network access is used.
"""
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import stat
from uuid import RFC_4122, UUID

import numpy as np
import tifffile


GRID = (211, 238)
SHAPE = (4220, 4760)
VOLUME = "20250821151531"
SOURCE = "20260220213127-on-20250821151531-9.366um.tifxyz"
# Only these two previous helper identities and their recorded folder names.
OWNERS = {
    "f60c5fdf-4d87-5df2-ab3f-7f71b40ce342": ({SOURCE, SOURCE+"-store"}, Path(SOURCE).stem),
    "31d4619f-0769-54cd-bd5d-712dc055b195": ({"20260220213127-w00-store"}, "20260220213127-w00-store"),
}
TILE = 128
# Original w00 geometry, registered to 20250821151531. The pinned helper
# copies these three files verbatim even when it changes the metadata UUID.
XYZ_SHA256 = {
    "x.tif": "e9ecdbe1481d9d50303cefe51d83e65dfa129f32e9921a4d28adc5b689326b9e",
    "y.tif": "ba2567e70adfa7a12b72448aa3b39f176a4156896085b429938e491507eff97f",
    "z.tif": "14a84cadd3a2216b0a32b3d3cc3852877f17a73c3564041779b95d5496c50762",
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def _canonical(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _pairs(items):
    d = dict(items)
    _require(len(items) == len(d), "duplicate metadata key")
    return d


def _ordinary(path, folder):
    info = path.lstat()
    mode = stat.S_ISDIR if folder else stat.S_ISREG
    _require(mode(info.st_mode) and not getattr(info, "st_file_attributes", 0)
             & stat.FILE_ATTRIBUTE_REPARSE_POINT, "expected ordinary local files and directories")
    _require(folder or info.st_nlink == 1, "independent files required")


def _inventory(root, names, pins=None):
    for parent in reversed(root.parents):
        _ordinary(parent, True)
    _ordinary(root, True)
    _require({p.name for p in root.iterdir()} == names, "unexpected or missing file in surface")
    for name in sorted(names):
        path = root/name
        _ordinary(path, False)
        if pins is not None:
            with path.open("rb") as stream:
                h = sha256()
                for block in iter(lambda: stream.read(1024*1024), b""):
                    h.update(block)
            _require(h.hexdigest() == pins[name], f"staged file bytes differ: {name}")


def _plane(path, shape, dtype):
    with tifffile.TiffFile(path) as tif:
        _require(len(tif.pages) == 1, f"expected a single page in {path.name}")
        p = tif.pages[0]
        _require(not p.subifds and p.axes == "YX" and p.shape == shape
                 and p.samplesperpixel == 1 and int(p.photometric) == 1
                 and p.dtype == np.dtype(dtype) and p.bitspersample == 8*np.dtype(dtype).itemsize
                 and int(p.tags.valueof("Orientation", 1)) == 1,
                 f"unexpected shape, sample type or TIFF layout: {path.name}")
        return np.ascontiguousarray(p.asarray(maxworkers=1), dtype=dtype)


def _meta(folder, owner, exported):
    path = folder/"meta.json"
    _require(path.stat().st_size <= 65536, "unexpected metadata size")
    d = json.loads(path.read_bytes(), object_pairs_hook=_pairs)
    keys = {"uuid", "scale", "type", "format", "bbox"}
    if exported:
        keys.update(("coordinates", "tiff_dimensions", "name"))
    _require(type(d) is dict and set(d) == keys | {"segment_ink_source_uuid"},
             "unknown or incomplete metadata")
    _require(d["uuid"] == owner and d["type"] == "seg" and d["format"] == "tifxyz",
             "surface owner or format mismatch")
    _require(d["segment_ink_source_uuid"] == "output_tifxyz", "unexpected source identity")
    _require(type(d["scale"]) is list and len(d["scale"]) == 2 and
             all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in d["scale"])
             and np.array_equal(np.float32(d["scale"]), np.float32([.05, .05])), "wrong grid scale")
    if exported:
        _require(d["coordinates"] == {"volume_uuid": VOLUME, "scale_factor": 1}
                 and type(d["coordinates"]["scale_factor"]) in (int, float)
                 and _canonical(d["tiff_dimensions"]) == _canonical(list(GRID[::-1])),
                 "wrong native coordinate frame or dimensions")
        _require(d["name"] == OWNERS[owner][1], "unexpected w00 surface title")
    return d


def _array(name, original, exported, desc, approved_sha=None, *, allow_inherited=False):
    """Verify the C-order raster and each physical tile, including short edges."""
    shape, dtype = list(original.shape), original.dtype.str
    _require(type(desc) is dict and type(desc.get("chunks")) is list, f"invalid descriptor: {name}")
    keys = desc["chunks"]
    spec = dict(dtype=dtype, shape=shape, byte_length=original.nbytes,
                storage=dict(layout="tiles", tile_size=TILE, version=1))
    if "source_revision" in desc:
        key = desc["source_revision"]
        _require(allow_inherited is True and isinstance(key, str)
                 and str(UUID(key)) == key and UUID(key).variant == RFC_4122,
                 f"unexpected inherited geometry array: {name}")
        # The separate history reader proves this revision and chain. It
        # remains essential even after the pixels and physical hashes match.
        spec["source_revision"] = key
    _require(_canonical({k:v for k,v in desc.items() if k != "chunks"}) == _canonical(spec),
             f"wrong or inherited array layout: {name}")
    total = math.ceil(shape[0]/TILE)*math.ceil(shape[1]/TILE)
    _require(len(keys) == total, f"unexpected tile count: {name}")
    digest = sha256(original).hexdigest()
    _require(approved_sha is None or digest == approved_sha, f"decoded witness mismatch: {name}")
    _require(sha256(exported).hexdigest() == digest, f"decoded export mismatch: {name}")
    index = 0
    for y in range(0, shape[0], TILE):
        for x in range(0, shape[1], TILE):
            block = np.s_[y:y+TILE, x:x+TILE]
            part = original[block]
            _require(np.array_equal(part, exported[block]), f"different exported samples: {name}")
            _require(sha256(part.tobytes(order="C")).hexdigest() == keys[index],
                     f"wrong physical tile: {name} at {index}")
            index += 1
    return dict(dtype=dtype, shape=shape, byte_length=original.nbytes, sha256=digest, tiles=total)


def verify_channels(staged, exported, expected, arrays, *, file_sha256=None,
                    expected_uuid=None, allow_inherited=False):
    """Verify w00 channel bytes. Both keyword pins are mandatory.

    expected maps each approved name to dtype, shape and SHA-256 of decoded
    pixels in row-major order. file_sha256 authenticates every original file
    by basename. arrays is the native geometry manifest's arrays dictionary.
    The caller must independently attest the store and export version.
    Only set allow_inherited=True when an independent ancestry check binds
    each source_revision to the same named array and prior content.
    """
    _require(type(allow_inherited) is bool, "expected a boolean inheritance flag")
    _require(isinstance(expected_uuid, str), "missing expected owner")
    uid = UUID(expected_uuid)
    _require(str(uid) == expected_uuid and uid.variant == RFC_4122, "expected canonical owner UUID")
    _require(type(expected) is dict and 1 <= len(expected) <= 2, "one or two named channels required")
    for name, pin in expected.items():
        _require(type(name) is str and len(name) <= 64 and re.fullmatch(r"ink(?:_[a-z0-9_]*[a-z0-9])?", name),
                 "unapproved channel name")
        _require(type(pin) is dict and _digest(pin.get("sha256")) and
                 _canonical(pin) == _canonical(dict(shape=list(SHAPE), dtype="|u1", sha256=pin["sha256"])),
                 "expected uint8 channel shape and decoded SHA-256")
    names = set(XYZ_SHA256) | {"meta.json"} | {name+".tif" for name in expected}
    _require(type(file_sha256) is dict and set(file_sha256) == names and
             all(_digest(v) for v in file_sha256.values()) and
             all(file_sha256[k] == digest for k, digest in XYZ_SHA256.items()),
             "expected the complete pinned w00 earlier file inventory")
    _require(type(arrays) is dict and set(arrays) == set(expected) | {"points"},
             "unexpected or missing native arrays")
    a, b = Path.cwd()/staged, Path.cwd()/exported
    _require(expected_uuid in OWNERS and a.name in OWNERS[expected_uuid][0],
             "unrecognized w00 owner or earlier source basename")
    _require(not a.samefile(b), "independent staged and exported copies required")
    _inventory(a, names, file_sha256)
    _inventory(b, names)
    before, now = _meta(a, expected_uuid, False), _meta(b, expected_uuid, True)
    _require(before["scale"] == now["scale"] and
             before.get("segment_ink_source_uuid") == now.get("segment_ink_source_uuid"),
             "source scale or identity changed")
    def xyz(folder):
        return np.stack([_plane(folder/(c+".tif"), GRID, "<f4") for c in "xyz"], axis=-1)
    points, other = xyz(a), xyz(b)
    valid = (points[..., :2] >= 0).all(axis=2) & (points[..., 2] > 0)
    _require(valid.any() and np.isfinite(points).all() and (points[~valid] == -1).all(),
             "unexpected coordinate sentinel or nonfinite point")
    verts = points[valid]
    bounds = [verts.min(axis=0).tolist(), verts.max(axis=0).tolist()]
    _require(now["bbox"] == bounds and before["bbox"] == bounds, "w00 bounds changed")
    base = _array("points", points, other, arrays["points"], allow_inherited=allow_inherited)
    channels = {}
    for name in sorted(expected):
        path = name+".tif"
        channels[name] = _array(name, _plane(a/path, SHAPE, "|u1"), _plane(b/path, SHAPE, "|u1"),
                                arrays[name], expected[name]["sha256"],
                                allow_inherited=allow_inherited)
    return dict(uuid=expected_uuid, volume_uuid=VOLUME, shape_yx=list(GRID), scale=now["scale"],
                ordered_xyz_sha256=base["sha256"], channels=channels)
