"""Exercise the cross-batch CLI contract on synthetic surfaces only."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
import tifffile


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "stage_tifxyz.py"
if not SCRIPT.is_file():
    SCRIPT = ROOT / "tool" / "stage_tifxyz.py"
SPEC = importlib.util.spec_from_file_location("stage_prior_cli", SCRIPT)
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)

NS = "d9055494-3872-4fcd-ae72-4226aa5f4ae0"
OTHER_NS = "d5a27f45-d597-4eb9-87ca-809a526598c0"
REAL_UUID = "40068208-1442-4d51-bed9-7f6e4304e919"


def surface(root, name, offset, *, uid="output_tifxyz", rotate=False):
    folder = root / (name + ".tifxyz")
    folder.mkdir(parents=True)
    y, x = np.indices((4, 7), dtype=np.float32)
    for axis, grid in zip("xyz", (x + 10 + offset, y + 20, x + y + 30)):
        grid[0, 0] = -1
        if rotate:
            grid = np.pad(np.rot90(grid), ((2, 1), (1, 2)), constant_values=-1)
        tifffile.imwrite(folder / (axis + ".tif"), grid)
    # Different mark values or additional invalid padding must not hide copies.
    tifffile.imwrite(folder / "mark.tif", np.full(grid.shape, 3 if rotate else 1, np.uint8))
    metadata = dict(type="seg", format="tifxyz", scale=[1, 1], uuid=uid)
    (folder / "meta.json").write_text(json.dumps(metadata), encoding="utf-8")
    return root


def run(source, output=None, *priors, verify=False, namespace=NS):
    args = [str(source)]
    if output is None:
        args.append("--check")
    else:
        args.append(str(output))
    if verify:
        args.append("--verify")
    args.extend(["--namespace", namespace])
    for prior in priors:
        args.extend(["--prior", str(prior)])
    return CLI.main(args)


def snapshot(path):
    return {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}


def rejected(source, *priors, namespace=NS):
    # First prove the new batch works on its own. A verify refusal must not
    # arise from a missing destination or an unrelated metadata error.
    alone = source.parent / "alone"
    run(source, alone, namespace=namespace)
    run(source, alone, verify=True, namespace=namespace)
    before = snapshot(source.parent)
    denied = source.parent / "denied"
    for dest, verify in [(None, False), (denied, False), (alone, True)]:
        with pytest.raises(SystemExit) as error:
            run(source, dest, *priors, verify=verify, namespace=namespace)
        assert error.value.code == 1  # data validation, not an unknown CLI flag
        assert not denied.exists()
        assert snapshot(source.parent) == before


@pytest.fixture
def first(tmp_path):
    source = surface(tmp_path / "first", "Alpha", 0)
    staged = tmp_path / "earlier"
    run(source, staged)
    return staged / "staging.json"


@pytest.mark.parametrize("name", ["Alpha", "aLPHA", "Ａlpha"])
def test_prior_folder_or_portable_alias_is_reserved_even_with_new_uuid(first, tmp_path, name):
    rejected(surface(tmp_path / "second", name, 80, uid=REAL_UUID), first)


def test_prior_derived_uuid_cannot_reappear_as_preserved(first, tmp_path):
    uid = json.loads(first.read_bytes())["surfaces"][0]["uuid"]
    rejected(surface(tmp_path / "second", "Beta", 80, uid=uid), first)


def test_preserved_uuid_cannot_repeat_under_a_new_name(tmp_path):
    first = surface(tmp_path / "first", "Alpha", 0, uid=REAL_UUID)
    run(first, tmp_path / "earlier")
    prior = tmp_path / "earlier" / "staging.json"
    rejected(surface(tmp_path / "second", "Beta", 80, uid=REAL_UUID), prior)


def test_prior_namespace_must_match_even_for_distinct_geometry(first, tmp_path):
    rejected(surface(tmp_path / "second", "Beta", 80), first, namespace=OTHER_NS)


@pytest.mark.parametrize("bad", [b"{", b"[]", b'{"schema_version": 1}', b'{"schema_version":1,"schema_version":1}'])
def test_malformed_prior_fails_without_publishing(tmp_path, bad):
    parent = tmp_path / "damaged"
    parent.mkdir()
    prior = parent / "staging.json"
    prior.write_bytes(bad)
    rejected(surface(tmp_path / "second", "Beta", 80), prior)


@pytest.mark.parametrize("offset", [0, 80])
def test_renamed_rotated_geometry_rejected_against_either_prior(first, tmp_path, offset):
    other = surface(tmp_path / "second", "Beta", 80)
    run(other, tmp_path / "second-out", first)
    second = tmp_path / "second-out" / "staging.json"
    candidate = surface(tmp_path / "third", "Gamma", offset, rotate=True)
    rejected(candidate, first, second)


def test_distinct_batches_verify_without_mutating_marks_or_prior_files(first, tmp_path):
    other = surface(tmp_path / "second", "Beta", 80)
    run(other, tmp_path / "second-out", first)
    second = tmp_path / "second-out" / "staging.json"
    source = surface(tmp_path / "third", "Gamma", 160, uid=REAL_UUID)
    old = snapshot(tmp_path)
    target = tmp_path / "third-out"
    run(source, None, first, second)
    assert snapshot(tmp_path) == old
    run(source, target, first, second)
    assert snapshot(target / "Gamma.tifxyz") == snapshot(source / "Gamma.tifxyz")
    after = snapshot(tmp_path)
    assert {key: after[key] for key in old} == old
    run(source, target, first, second, verify=True)
    assert snapshot(tmp_path) == after


@pytest.mark.parametrize("problem", ["bad_hash", "missing_grid", "changed_identity"])
def test_invalid_prior_record_with_valid_outer_schema(first, tmp_path, problem):
    damaged = json.loads(first.read_bytes())
    record = damaged["surfaces"][0]
    if problem == "bad_hash":
        record["geometry_sha256"] = "0" * 63
    elif problem == "missing_grid":
        del record["files"]["z.tif"]
    else:
        record["uuid"] = REAL_UUID
    prior = tmp_path / "damaged" / "staging.json"
    prior.parent.mkdir()
    prior.write_text(json.dumps(damaged), encoding="utf-8")
    rejected(surface(tmp_path / "second", "Beta", 80), prior)


def test_conflict_between_independent_past_batches_blocks_a_distinct_batch(first, tmp_path):
    # These two earlier copies were prepared without checking each other.
    other = surface(tmp_path / "second", "Beta", 0, rotate=True)
    run(other, tmp_path / "second-out")
    second = tmp_path / "second-out" / "staging.json"
    candidate = surface(tmp_path / "third", "Gamma", 160)
    run(candidate, None, first)
    run(candidate, None, second)
    rejected(candidate, first, second)
