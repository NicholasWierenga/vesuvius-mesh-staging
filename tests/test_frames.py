"""Synthetic tests of reviewed placeholder keys and surface frame identity."""
import importlib.util
import json
from pathlib import Path
import uuid

import numpy as np
import pytest
import tifffile


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "stage_tifxyz.py"
if not SCRIPT.is_file():
    SCRIPT = ROOT / "tool" / "stage_tifxyz.py"
SPEC = importlib.util.spec_from_file_location("stage_frames_cli", SCRIPT)
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)

NS = uuid.UUID("1d0bef55-df46-47cf-b70e-b39a55d2d95f")
GENUINE = "b4ccda5b-bf24-4da4-840c-37ced085f482"
FRAME = "20410401070000"
OTHER = "20410402080000"
SEG = "20410501070000"
NEXT = "20410502070000"


def mesh(root, stem, offset, key="output_tifxyz", volume=None):
    folder = root / (stem + ".tifxyz")
    folder.mkdir(parents=True)
    i, j = np.indices((4, 6), dtype=np.float32)
    for axis, grid in zip("xyz", (j + offset + 5, i + 15, i + j + 25)):
        tifffile.imwrite(folder / f"{axis}.tif", grid, metadata=None)
    obj = dict(type="seg", format="tifxyz", scale=[1, 1],
               provenance={"uuid": key}, uuid=key)
    if volume is not None:
        obj["volume"] = volume
    (folder / "meta.json").write_text(json.dumps(obj), encoding="utf-8")
    return folder


def invoke(src, dst=None, *flags, verify=False):
    args = [str(src), "--check" if dst is None else str(dst), "--namespace", str(NS)]
    if verify:
        args.append("--verify")
    CLI.main([*args, *map(str, flags)])


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def refuse(src, *flags):
    before = snapshot(src.parent)
    dst = src.parent / "refused"
    for path in (None, dst):
        with pytest.raises(SystemExit) as failure:
            invoke(src, path, *flags)
        assert failure.value.code in (1, 2)
        assert not dst.exists()
        assert snapshot(src.parent) == before


def stage_and_verify(src, dst, *flags):
    original = snapshot(src)
    invoke(src, None, *flags)
    invoke(src, dst, *flags)
    staged = snapshot(dst)
    invoke(src, dst, *flags, verify=True)
    assert snapshot(src) == original and snapshot(dst) == staged
    for folder in src.iterdir():
        meta = json.loads((folder / "meta.json").read_bytes())
        if meta["uuid"] != GENUINE:
            meta["uuid"] = str(uuid.uuid5(NS, "patch:" + folder.name))
        assert json.loads((dst / folder.name / "meta.json").read_bytes()) == meta
    return dst / "staging.json"


def test_out_requires_explicit_review_and_more_than_one_surface(tmp_path):
    src = tmp_path / "in"
    mesh(src, "a", 1, "out")
    # The nested provenance key does not count as a second occurrence.
    refuse(src, "--placeholder", "out")
    mesh(src, "b", 2, "out")
    refuse(src)
    refuse(src, "--placeholder", "OUT")
    stage_and_verify(src, tmp_path / "staged", "--placeholder", "out")


def test_placeholder_options_are_separate_and_preserve_canonical_ids(tmp_path):
    src = tmp_path / "in"
    for n, key in enumerate(("out", "out", "draft", "draft", GENUINE, "output_tifxyz")):
        mesh(src, f"s{n}", n, key)
    refuse(src, "--placeholder", "out")
    stage_and_verify(src, tmp_path / "staged", "--placeholder", "draft", "--placeholder", "out")


@pytest.mark.parametrize("key", [GENUINE, GENUINE.upper(), GENUINE.replace("-", ""),
                                  "{" + GENUINE + "}", "00000000-0000-0000-0000-000000000000"])
def test_repeated_uuid_like_values_cannot_be_rewritten(tmp_path, key):
    src = tmp_path / "in"
    mesh(src, "a", 1, key)
    mesh(src, "b", 2, key)
    refuse(src, "--placeholder", key)


def test_matching_frame_hints_with_resolution_suffix(tmp_path):
    src = tmp_path / "in"
    mesh(src, SEG + "-on-" + FRAME + "-9um", 1, volume=FRAME)
    mesh(src, NEXT + "-on-" + FRAME + "-9um", 2, volume=FRAME + "-9um")
    stage_and_verify(src, tmp_path / "staged")


@pytest.mark.parametrize("volume", [OTHER, OTHER + "-9um"])
def test_conflicting_frame_on_one_surface_fails(tmp_path, volume):
    src = tmp_path / "in"
    mesh(src, SEG + "-on-" + FRAME + "-9um", 1, volume=volume)
    refuse(src)


@pytest.mark.parametrize("a,va,b,vb", [
    (SEG + "-on-" + FRAME, None, NEXT + "-on-" + OTHER, None),
    ("a", FRAME + "-9um", "b", OTHER),
    (SEG + "-on-" + FRAME, None, "b", OTHER + "-9um"),
    (SEG + "-source", None, SEG + "-on-" + FRAME + "-9um", None),
    (SEG + "-on-" + FRAME + "-v1", None, SEG + "-on-" + FRAME + "-v2", None),
])
def test_changed_coordinates_do_not_hide_conflicts(tmp_path, a, va, b, vb):
    """Same guard in one batch, preflight, staging and prior-aware verification."""
    first, second = tmp_path / "first", tmp_path / "second"
    mesh(first, a, 10, volume=va)
    mesh(second, b, 37, key=GENUINE, volume=vb)
    prior = stage_and_verify(first, tmp_path / "prior")
    dst = tmp_path / "next"
    stage_and_verify(second, dst)
    refuse(second, "--prior", prior)
    before = snapshot(tmp_path)
    with pytest.raises(SystemExit) as failure:
        invoke(second, dst, "--prior", prior, verify=True)
    assert failure.value.code == 1 and snapshot(tmp_path) == before
    mesh(first, b, 37, key=GENUINE, volume=vb)
    refuse(first)


def test_prior_with_reviewed_placeholder_does_not_authorize_current_input(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    mesh(first, "old-a", 11, "out", FRAME)
    mesh(first, "old-b", 12, "out", FRAME)
    prior = stage_and_verify(first, tmp_path / "prior", "--placeholder", "out")
    mesh(second, "new-a", 20, volume=FRAME)
    stage_and_verify(second, tmp_path / "next", "--prior", prior)
    mesh(second, "new-b", 21, "out", FRAME)
    refuse(second, "--prior", prior, "--placeholder", "out")



def test_negative_xy_requires_review_and_positive_z(tmp_path):
    src = tmp_path/"original"
    folder = mesh(src, "offset", 0)
    path = folder/"x.tif"
    grid = tifffile.imread(path)
    grid[0, 0] = -0.125
    tifffile.imwrite(path, grid, metadata=None)
    dest = tmp_path/"result"
    with pytest.raises(SystemExit):
        invoke(src, dest)
    assert not dest.exists()
    flag = "--allow-negative-xy"
    invoke(src, dest, flag)
    invoke(src, dest, flag, verify=True)
    assert path.read_bytes() == (dest/folder.name/"x.tif").read_bytes()
    with pytest.raises(SystemExit):
        invoke(src, dest, verify=True)
    for axis, value in [("x", -1.), ("y", -1.), ("z", 0.), ("z", -0.2)]:
        path = folder/(axis+".tif")
        previous = path.read_bytes()
        values = tifffile.imread(path)
        values[0, 0] = value
        tifffile.imwrite(path, values, metadata=None)
        with pytest.raises(SystemExit):
            invoke(src, tmp_path/"bad", flag)
        assert not (tmp_path/"bad").exists()
        path.write_bytes(previous)
