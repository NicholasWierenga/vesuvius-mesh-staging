"""Offline checks using generated grayscale values and fictitious geometry."""
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
import tifffile

from ink_owner import channel_checks as checks


def _manifest(a):
    """Reference implementation via row slices. Never pad a partial tile."""
    chunks = []
    for y in range(0, a.shape[0], 128):
        for x in range(0, a.shape[1], 128):
            h = sha256()
            for row in a[y:y+128]:
                h.update(row[x:x+128].tobytes())
            chunks.append(h.hexdigest())
    return dict(shape=list(a.shape), dtype=a.dtype.newbyteorder("<").str,
                byte_length=a.nbytes, chunks=chunks,
                storage=dict(layout="tiles", tile_size=128, version=1))


def _hash(path):
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def case(tmp_path, monkeypatch):
    # Two small maps still include both right and bottom partial tiles.
    grid = (7, 8)
    shape = (140, 160)
    monkeypatch.setattr(checks, "GRID", grid)
    monkeypatch.setattr(checks, "SHAPE", shape)
    uid, (names, title) = next(iter(checks.OWNERS.items()))
    staged, exported = tmp_path/sorted(names)[0], tmp_path/"native"
    staged.mkdir()
    exported.mkdir()
    iy, ix = np.indices(grid, dtype=np.float32)
    points = np.stack([ix+5, iy+10, ix+iy+20], axis=-1).astype("<f4")
    bounds = [points.min(axis=(0,1)).tolist(), points.max(axis=(0,1)).tolist()]
    plain = dict(format="tifxyz", type="seg", uuid=uid, scale=[.05,.05],
                 bbox=bounds, segment_ink_source_uuid="output_tifxyz")
    native = dict(plain, name=title, tiff_dimensions=list(grid[::-1]),
                  coordinates=dict(volume_uuid=checks.VOLUME, scale_factor=1.))
    for folder, meta in ((staged,plain), (exported,native)):
        (folder/"meta.json").write_text(json.dumps(meta), encoding="utf-8")
        for k, axis in enumerate("xyz"):
            tifffile.imwrite(folder/f"{axis}.tif",points[...,k], metadata=None)
    monkeypatch.setattr(checks, "XYZ_SHA256", {p.name:_hash(p) for p in staged.glob("?.tif")})
    y, x = np.indices(shape)
    arrays = {"points":_manifest(points)}
    expected = {}
    for name, signal in (("ink", x+3*y), ("ink_reverse", 7*x-y+13)):
        a = (signal % 251).astype("u1")
        tifffile.imwrite(staged/f"{name}.tif",a, metadata=None)
        tifffile.imwrite(exported/f"{name}.tif",a, compression="deflate", metadata=None)
        arrays[name] = _manifest(a)
        expected[name] = dict(dtype="|u1",shape=list(shape),sha256=sha256(a).hexdigest())
    return dict(staged=staged,exported=exported,expected=expected,arrays=arrays,
                file_sha256={p.name:_hash(p) for p in staged.iterdir()}, expected_uuid=uid)


def test_equal_samples_different_containers_and_one_channel(case):
    assert _hash(case["staged"]/"ink.tif") != _hash(case["exported"]/"ink.tif")
    result = checks.verify_channels(**case)
    assert set(result["channels"]) == {"ink", "ink_reverse"}
    assert result["channels"]["ink"]["tiles"] == 4
    assert result["channels"]["ink"]["sha256"] == case["expected"]["ink"]["sha256"]
    for folder in ("staged", "exported"):
        (case[folder]/"ink_reverse.tif").unlink()
    del case["arrays"]["ink_reverse"], case["expected"]["ink_reverse"], case["file_sha256"]["ink_reverse.tif"]
    assert list(checks.verify_channels(**case)["channels"]) == ["ink"]


@pytest.mark.parametrize("swap", ["exported", "staged", "manifest", "trusted_hash"])
def test_names_cannot_be_exchanged(case, swap):
    if swap in ("staged", "exported"):
        a, b = [case[swap]/f"{name}.tif" for name in ("ink", "ink_reverse")]
        left, right = a.read_bytes(), b.read_bytes()
        a.write_bytes(right)
        b.write_bytes(left)
        if swap == "staged":
            # Even if someone recomputes the container inventory, the independent
            # per-name decoded pins still identify the swapped images.
            case["file_sha256"].update({a.name:_hash(a), b.name:_hash(b)})
    else:
        target = case["arrays" if swap == "manifest" else "expected"]
        target["ink"], target["ink_reverse"] = target["ink_reverse"], target["ink"]
    with pytest.raises(ValueError):
        checks.verify_channels(**case)


@pytest.mark.parametrize("issue", ["tiles", "missing_tile", "dimension", "dtype", "page", "pixels",
                                    "extra_file", "extra_array", "unknown_name", "owner", "file_pin"])
def test_modified_input_refused(case, issue):
    p = case["exported"]/"ink.tif"
    a = tifffile.imread(p, maxworkers=1)
    desc = case["arrays"]["ink"]
    if issue == "tiles":
        chunks = desc["chunks"]
        chunks[1], chunks[2] = chunks[2], chunks[1]
    elif issue == "missing_tile":
        desc["chunks"].pop()
    elif issue == "dimension":
        tifffile.imwrite(p, a.T)
    elif issue == "dtype":
        tifffile.imwrite(p, a.astype("<u2"))
    elif issue == "page":
        tifffile.imwrite(p, np.stack([a,a]), photometric="minisblack")
    elif issue == "pixels":
        a[-1,-1] ^= 1
        tifffile.imwrite(p, a)
    elif issue == "extra_file":
        (p.parent/"mask.tif").write_bytes(b"unexpected")
    elif issue == "extra_array":
        case["arrays"]["mask"] = desc
    elif issue == "unknown_name":
        case["expected"]["inked"] = case["expected"].pop("ink")
    elif issue == "owner":
        case["expected_uuid"] = str(uuid4())
    elif issue == "file_pin":
        case["file_sha256"]["ink.tif"] = "a"*64
    with pytest.raises(ValueError):
        checks.verify_channels(**case)


def test_explicit_inheritance_still_checks_tiles(case):
    arrays = case["arrays"]
    arrays["points"]["source_revision"] = str(uuid4())
    arrays["ink"]["source_revision"] = str(uuid4())
    with pytest.raises(ValueError):
        checks.verify_channels(**case)
    result = checks.verify_channels(**case, allow_inherited=True)
    assert len(result["channels"]) == 2
    arrays["ink"]["source_revision"] = "invalid"
    with pytest.raises(ValueError):
        checks.verify_channels(**case, allow_inherited=True)
    arrays["ink"]["source_revision"] = str(uuid4())
    arrays["ink"]["chunks"][-1] = "0"*64
    with pytest.raises(ValueError):
        checks.verify_channels(**case, allow_inherited=True)


def test_native_tile_edges_at_full_resolution():
    # Use one 20 MB array and two views. No source pixels or native tools.
    a = np.empty((4220,4760), dtype=np.uint8)
    a[:] = np.arange(4760, dtype=np.uint8)
    a += np.arange(4220, dtype=np.uint8)[:,None]
    desc = _manifest(a)
    assert len(desc["chunks"]) == 33 * 38
    assert a[-124:,-24:].size == 2976
    assert desc["chunks"][-1] == sha256(a[-124:,-24:].tobytes()).hexdigest()
    assert checks._array("ink", a, a.view(), desc)["tiles"] == 1254
    padded = np.pad(a[-124:,-24:], ((0,4),(0,104)))
    desc["chunks"][-1] = sha256(padded.tobytes()).hexdigest()
    with pytest.raises(ValueError, match="tile"):
        checks._array("ink", a, a.view(), desc)
