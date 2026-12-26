"""Offline tests with artificial points, identity evidence and channel samples."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest
import tifffile

from marked139 import mark_check as check


@pytest.fixture
def case(tmp_path, monkeypatch):
    folder = tmp_path/"unrelated-directory-name"
    folder.mkdir()
    y, x = np.indices(check.SHAPE, dtype=np.float32)
    xyz = np.stack([x + 1, y + 2, x + y + 3], axis=2)
    for i, axis in enumerate("xyz"):
        tifffile.imwrite(folder/(axis+".tif"), xyz[..., i])
    mark = np.zeros(check.SHAPE, np.uint8)
    mark[10, :41] = np.arange(1, 42, dtype=np.uint8)
    fixture = tmp_path/"input.tif"
    tifffile.imwrite(fixture, mark)
    tifffile.imwrite(folder/"mark.tif", mark, compression="deflate")
    monkeypatch.setattr(check, "MARK_SHA256", sha256(mark).hexdigest())
    scale = [.05, .08]
    frame = dict(volume_uuid=check.VOLUME, scale_factor=1.)
    title = "synthetic-title"
    meta = dict(uuid=check.OWNER, uuid_derivation=check.DERIVATION, type="seg", format="tifxyz",
                coordinates=frame, scale=scale, name=title, tiff_dimensions=list(check.SHAPE[::-1]),
                bbox=[xyz.min(axis=(0,1)).tolist(), xyz.max(axis=(0,1)).tolist()])
    (folder/"meta.json").write_text(json.dumps(meta), encoding="utf-8")
    ref = dict(store=str(uuid4()), generation=str(uuid4()), object=check.OWNER, version=29)
    def desc(a):
        return dict(dtype=a.dtype.newbyteorder("<").str, shape=list(a.shape),
                    sha256=sha256(a).hexdigest(), byte_length=a.nbytes)
    rec = dict(uuid=check.OWNER, name=title, version=ref["version"],
               version_store=ref["store"], version_generation=ref["generation"])
    obj = dict(uuid=check.OWNER, kind="surface", retired=False, coordinates=frame, reference=ref,
               geometry_attributes=dict(scale=scale), record=rec, arrays=dict(points=desc(xyz),mark=desc(mark)))
    return folder, obj, fixture


def test_compare_decoded_samples_not_container_bytes(case):
    folder, obj, fixture = case
    assert fixture.read_bytes() != (folder/"mark.tif").read_bytes()
    result = check.verify_mark_export(*case)
    assert result == dict(mark_sha256=check.MARK_SHA256, ordered_xyz_sha256=obj["arrays"]["points"]["sha256"],
                          shape_yx=list(check.SHAPE), mark_nonzero=41)


@pytest.mark.parametrize("error", ["missing_mark", "forged", "unexpected", "owner", "frame", "scale",
                                   "title", "dimensions", "metadata_uuid", "binding", "extra_mask", "reversed_xyz"])
def test_receipt_and_export_must_agree(case, error):
    folder, obj, fixture = case
    meta = json.loads((folder/"meta.json").read_bytes())
    if error == "missing_mark":
        del obj["arrays"]["mark"]
    elif error == "forged":
        obj["arrays"]["mark"]["sha256"] = "a"*64
    elif error == "unexpected":
        obj["arrays"]["valid"] = obj["arrays"]["mark"]
    elif error == "owner":
        obj["uuid"] = str(uuid4())
    elif error == "frame":
        meta["coordinates"]["scale_factor"] = 4
    elif error == "scale":
        meta["scale"].reverse()
    elif error == "title":
        meta["name"] = "different"
    elif error == "dimensions":
        meta["tiff_dimensions"].reverse()
    elif error == "metadata_uuid":
        meta["uuid"] = str(uuid4())
    elif error == "binding":
        meta["coordinate_binding"] = {"unknown": True}
    elif error == "extra_mask":
        shutil.copyfile(fixture, folder/"mask.tif")
    else:
        p = folder/"x.tif"
        tifffile.imwrite(p, tifffile.imread(p, maxworkers=1)[:, ::-1])
    (folder/"meta.json").write_text(json.dumps(meta),encoding="utf-8")
    with pytest.raises(ValueError):
        check.verify_mark_export(*case)


@pytest.mark.parametrize("problem", ["extra_page", "wrong_dtype", "transpose", "erase", "move", "swap", "fixture"])
def test_channels_must_match_in_shape_location_and_value(case, problem):
    folder, _, fixture = case
    mark = tifffile.imread(fixture, maxworkers=1)
    path = folder/"mark.tif"
    if problem == "extra_page":
        tifffile.imwrite(path, np.stack([mark, mark]), photometric="minisblack")
    elif problem == "wrong_dtype":
        tifffile.imwrite(path, mark.astype("u2"))
    elif problem == "transpose":
        tifffile.imwrite(path, mark.T)
    else:
        if problem == "erase":
            mark[10, 0] = 0
        elif problem == "move":
            mark = np.roll(mark, 1, axis=0)
        else:
            mark[10, :2] = mark[10, 1::-1]
        tifffile.imwrite(fixture if problem=="fixture" else path, mark)
    with pytest.raises(ValueError):
        check.verify_mark_export(*case)


def test_export_pins_exact_receipt_and_never_runs_on_missing_evidence(case, tmp_path, monkeypatch):
    folder, obj, fixture = case
    replica = tmp_path/"closed-test-file"
    replica.write_bytes(b"no database")
    calls = []
    monkeypatch.setattr(check.shutil, "which", lambda name: "mock-only")
    def fake(args, **kwargs):
        assert args[0] == "mock-only" and "--valid-only" not in args and "--overwrite" not in args
        opts = dict(zip(args[1::2], args[2::2]))
        ref = obj["reference"]
        assert opts["--generation"] == ref["generation"] and opts["--store"] == ref["store"]
        assert opts["--version"] == str(ref["version"]) and opts["--uuid"] == ref["object"]
        assert Path(opts["--db"]) == replica.resolve()
        calls.append(Path(opts["--output"]))
        shutil.copytree(folder, calls[-1])
        return SimpleNamespace(returncode=0, stdout=f"Exported version {ref['version']} (generation {ref['generation']}) to fixture")
    monkeypatch.setattr(check.subprocess, "run", fake)
    assert check.export_owner(replica, obj, fixture, tmp_path)["mark_nonzero"] == 41
    assert not calls[0].exists()
    obj["reference"]["version"] += 1
    with pytest.raises(ValueError):
        check.export_owner(replica, obj, fixture, tmp_path)
    obj["reference"]["version"] -= 1
    del obj["arrays"]["mark"]
    with pytest.raises(ValueError):
        check.export_owner(replica, obj, fixture, tmp_path)
    assert len(calls) == 1

