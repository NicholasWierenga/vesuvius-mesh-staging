"""Offline scalar GRID, native validity, scale and channel equality tests."""
import hashlib
import json

import numpy as np
import pytest
import tifffile

try:
    from recovery139.surface_match import classify, local_signature, stored_signature
except ModuleNotFoundError:
    from surface_match import classify, local_signature, stored_signature


def surface(folder, xyz=None, scale=(.05, .04)):
    if xyz is None:
        y, x = np.indices((4, 5), dtype=np.float32)
        xyz = np.stack((10+x, y+30, y+x+5), axis=-1)
    folder.mkdir()
    (folder/"meta.json").write_text(json.dumps({"scale": list(scale)}))
    for i, axis in enumerate("xyz"):
        tifffile.imwrite(folder/f"{axis}.tif", xyz[..., i], photometric="minisblack")
    return xyz


def test_exact_digest_scale_and_order(tmp_path):
    root = tmp_path/"p.tifxyz"
    xyz = surface(root)
    xyz[0, 0] = [-3., -7., 5.]
    xyz[1, 0] = -1
    surface(tmp_path/"b.tifxyz", xyz)
    sig = local_signature(tmp_path/"b.tifxyz")
    stored = stored_signature(xyz.astype(">f8"), [.05, .04])
    assert stored == json.loads(json.dumps(sig))
    assert sig["shape_yx"] == [4, 5]
    assert sig["scale"] == np.asarray([.05, .04], np.float32).tolist()
    assert sig["ordered_xyz_sha256"] == hashlib.sha256(xyz.astype("<f4").tobytes()).hexdigest()
    sorted_xyz = np.asarray(sorted(map(tuple, xyz[xyz[..., 2]>0])), dtype="<f4")
    assert sig["geometry_sha256"] == hashlib.sha256(sorted_xyz.tobytes()).hexdigest()
    assert classify(stored, {"a": sig})["status"] == "exact"
    assert classify(stored, {"a": local_signature(root)})["status"] == "unmatched"
    assert classify(stored, {"a": stored_signature(xyz, [.04,.05])})["status"] == "changed"


def test_invalid_source_coordinates_are_canonicalized_only_at_ingest(tmp_path):
    a = surface(tmp_path/"base").astype(np.float64)
    a[0, 0, 0], a[0, 1, 1], a[0, 2, 1] = np.nan, np.inf, -1
    a[0, 3, 2], a[0, 4, 2] = 0, -.1
    a[1, 0, 0] = -1.000000001  # rounds to float32 -1
    a[1, 1] = [-2., -.5, 3.]
    surface(tmp_path/"invalid", a)
    canonical = a.astype(np.float32)
    canonical[0] = -1
    canonical[1, 0] = -1
    sig = local_signature(tmp_path/"invalid")
    assert sig == stored_signature(canonical, [.05,.04])
    with pytest.raises(ValueError):
        stored_signature(a, [.05, .04])
    with pytest.raises(ValueError):
        stored_signature(np.full((4,5,3), -1., dtype="f4"), [.05,.04])


def test_rotated_reversed_and_repadded_are_ambiguous(tmp_path):
    a = surface(tmp_path/"a")
    sig = local_signature(tmp_path/"a")
    for q in (np.rot90(a), a[::-1], np.pad(a, ((1,2),(0,1),(0,0)), constant_values=-1)):
        other = stored_signature(q, [.05,.04])
        assert other["geometry_sha256"] == sig["geometry_sha256"]
        assert other["ordered_xyz_sha256"] != sig["ordered_xyz_sha256"]
        for candidates in ({"reindexed": other}, {"exact": sig, "reindexed": other}):
            assert classify(sig, candidates)["status"] == "ambiguous"


def test_mask_is_separate_first_sample_page_zero_all_block_values(tmp_path):
    root = tmp_path/"mask"
    xyz = surface(root)
    raw = np.zeros((8, 15, 3), dtype=np.uint16)
    raw[..., 0] = 256
    raw[2, 5, 0] = 254
    raw[4, 7, 0] = 255
    with tifffile.TiffWriter(root/"mask.tif") as writer:
        writer.write(raw, photometric="rgb")
        writer.write(np.zeros_like(raw), photometric="rgb")
    valid = np.full((4,5),255,dtype=np.uint8)
    valid[1,1] = 0
    sig = local_signature(root)
    assert stored_signature(xyz, [.05,.04], {"valid":valid}) == sig
    missing = stored_signature(xyz, [.05,.04])
    assert missing["ordered_xyz_sha256"] == sig["ordered_xyz_sha256"]
    assert classify(sig, {"no_mask": missing})["status"] == "changed"
    altered = xyz.copy()
    altered[1,1] = -1
    assert stored_signature(altered, [.05,.04], {"valid":valid}) != sig


def test_marks_are_channels_and_auxiliary_planes_are_interleaved(tmp_path):
    root = tmp_path/"multichannel"
    xyz = surface(root)
    mark = np.arange(20, dtype="u1").reshape(4,5)
    rgb = np.arange(3*8*15, dtype=">u2").reshape(3,8,15)
    tifffile.imwrite(root/"mark.tif",mark)
    tifffile.imwrite(root/"other.tiff",rgb, photometric="rgb", planarconfig="separate")
    stored = {"mark":mark, "other":np.moveaxis(rgb,0,-1).astype("<u2")}
    sig = local_signature(root)
    assert sig == stored_signature(xyz,[.05,.04],stored)
    assert sig["channels"]["mark"]["dtype"] == "|u1"
    assert sig["channels"]["other"]["shape"] == [8,15,3]
    mark[0,0] = 255
    changed = stored_signature(xyz,[.05,.04],stored)
    assert classify(sig, {"modified": changed})["status"] == "changed"
    with pytest.raises(ValueError):
        stored_signature(xyz, [.05,.04], {"valid":mark.astype("<u2")})


@pytest.mark.parametrize("name", ["mark.tif", "mask.tif", "valid.tif", "points.tif"])
def test_reserved_or_misaligned_sidecars_do_not_match(tmp_path, name):
    root = tmp_path/"bad"
    surface(root)
    tifffile.imwrite(root/name,np.ones((7,5), np.uint8))
    with pytest.raises(ValueError):
        local_signature(root)
