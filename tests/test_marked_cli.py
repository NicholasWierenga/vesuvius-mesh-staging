"""CLI guard tests with inert files only. No database or native execution."""

import sqlite3
import sys
from argparse import Namespace
from hashlib import sha256

import pytest
from marked139 import demo, ledger, plan
from marked139.guard import MARK, OWNER


def files(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


@pytest.fixture(autouse=True)
def no_native(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("preflight reached native or database work")

    monkeypatch.setattr(demo.subprocess, "run", forbidden)
    monkeypatch.setattr(sqlite3, "connect", forbidden)
    monkeypatch.setattr(plan.inventory, "inventory", forbidden)
    monkeypatch.setattr(plan, "capture", forbidden)
    monkeypatch.setattr(plan.recover, "dataset", forbidden)


@pytest.mark.parametrize(
    "location", ["originals/result.csv", "pairs/result.csv", "existing.csv", "late.csv", "interrupted.csv"]
)
def test_demo_output_guard(tmp_path, monkeypatch, location):
    originals, pairs = tmp_path / "originals", tmp_path / "pairs"
    originals.mkdir()
    pairs.mkdir()
    (tmp_path / "existing.csv").write_bytes(b"previous")
    out = tmp_path / location
    before = files(tmp_path)

    def simulate(*args, **kwargs):
        assert location in ("late.csv", "interrupted.csv")
        if location == "late.csv":
            out.write_bytes(b"another writer")
        return {"total_surfaces": 37}

    if location == "interrupted.csv":
        write = demo.csv.DictWriter.writerow

        def interrupted(writer, row):
            if row["total_surfaces"] == 37:
                raise OSError("simulated failure after the header")
            return write(writer, row)

        monkeypatch.setattr(demo.csv.DictWriter, "writerow", interrupted)
    monkeypatch.setattr(demo, "exercise", simulate)
    args = [originals, out, "--pairs", pairs, "--owner", OWNER, "--channel", "mark", "--mark-sha256", MARK]
    monkeypatch.setattr(sys, "argv", ["demo", *map(str, args)])
    with pytest.raises((OSError, ValueError, SystemExit)) as exc:
        demo.main()
    if isinstance(exc.value, SystemExit):
        assert exc.value.code != 0
    if location == "interrupted.csv":
        assert "simulated failure" in str(exc.value)
    if location == "late.csv":
        before[out.relative_to(tmp_path)] = b"another writer"
    assert files(tmp_path) == before


def test_planner_publication_never_replaces_empty_competitor(tmp_path):
    # A plain POSIX rename can replace an empty directory after preflight.
    source, out = tmp_path / "ready", tmp_path / "competing"
    source.mkdir()
    (source / "plan.json").write_bytes(b"private proposal")
    out.mkdir()
    before = files(tmp_path)
    with pytest.raises((OSError, ValueError)):
        plan.publish(source, out)
    assert files(tmp_path) == before


@pytest.mark.parametrize("option", ["--db", "--snapshot", "--bare", "--after"])
def test_demo_has_no_external_store_argument(tmp_path, monkeypatch, option):
    out = tmp_path / "result.csv"
    originals, pairs = tmp_path / "originals", tmp_path / "pairs"
    originals.mkdir()
    pairs.mkdir()
    args = [
        originals,
        out,
        "--pairs",
        pairs,
        "--owner",
        OWNER,
        "--channel",
        "mark",
        "--mark-sha256",
        MARK,
        option,
        tmp_path / "not-a-database",
    ]
    monkeypatch.setattr(sys, "argv", ["demo", *map(str, args)])
    monkeypatch.setattr(demo, "exercise", lambda *a, **kw: pytest.fail("accepted an external store"))
    before = files(tmp_path)
    with pytest.raises(SystemExit) as exc:
        demo.main()
    assert exc.value.code == 2
    assert files(tmp_path) == before


@pytest.fixture
def inputs(tmp_path):
    staged = tmp_path / "staged"
    staged.mkdir()
    bare, marked, fixture = (tmp_path / name for name in ("bare.vcobj", "marked.vcobj", "mark.tif"))
    for path in (bare, marked, fixture):
        path.write_bytes(path.name.encode())
    return [staged, bare, marked, fixture, tmp_path / "proposal"]


def refused(paths, **extra):
    staged, bare, marked, fixture, out = paths
    args = Namespace(
        stage=staged,
        bare=bare,
        marked=marked,
        fixture=fixture,
        output=out,
        owner=OWNER,
        channel="mark",
        mark_sha256=MARK,
        bare_sha256=sha256(bare.read_bytes()).hexdigest(),
        marked_sha256=sha256(marked.read_bytes()).hexdigest(),
        after=None,
        after_sha256=None,
        plan_sha256=None,
    )
    vars(args).update(extra)
    with pytest.raises((OSError, ValueError)):
        plan.run(args)


@pytest.mark.parametrize(
    "extra",
    [
        {"after": True},
        {"after_sha256": MARK},
        {"plan_sha256": MARK},
        {"after_sha256": MARK, "plan_sha256": MARK},
        {"after": True, "after_sha256": MARK},
        {"after": True, "plan_sha256": MARK},
        {"plan_sha256": ""},
    ],
)
def test_partial_verification_never_switches_to_planning(tmp_path, inputs, extra):
    if "after" in extra:
        after = tmp_path / "after.vcobj"
        after.write_bytes(b"inert")
        extra = {**extra, "after": after}
    before = files(tmp_path)
    refused(inputs, **extra)
    assert files(tmp_path) == before


@pytest.mark.parametrize("case", ["existing", "nested", "wal", "owner", "same_input", "fixture_alias"])
def test_disjoint_inputs_and_output(tmp_path, inputs, case):
    stage, bare, marked, _, out = inputs
    if case == "existing":
        out.mkdir()
    elif case == "nested":
        inputs[4] = stage / "missing"
    elif case == "wal":
        inputs[4] = tmp_path / (bare.name + "-wal")
    elif case == "owner":
        inputs[4] = tmp_path / (marked.name + "-owner")
    elif case == "same_input":
        inputs[2] = bare
    else:
        inputs[3] = marked
    before = files(tmp_path)
    refused(inputs)
    assert files(tmp_path) == before


@pytest.mark.parametrize("late", ["fixture", "marked", "stage", "competitor"])
def test_recheck_and_cleanup_before_publication(tmp_path, inputs, monkeypatch, late):
    """Stub only expensive steps. Keep copying, final checks and cleanup real."""
    stage, _, marked, fixture, out = inputs
    folder = "tiny.tifxyz"
    source = stage / folder / "x.tif"
    source.parent.mkdir()
    source.write_bytes(b"placeholder")
    entry = {"folder": folder, "files": {source.name: sha256(source.read_bytes()).hexdigest()}}
    manifest = {"surfaces": [entry]}
    (stage / "staging.json").write_bytes(plan.stage.manifest_bytes(manifest))
    before = files(tmp_path)

    def fake_inventory(src, staged, namespace, receipt, *args, **kwargs):
        receipt.write_bytes(b'{"schema_version":1,"objects":[]}')
        return sha256(receipt.read_bytes()).hexdigest()

    check = plan.recover.check_result

    def intervene(*args):
        check(*args)
        assert args[0].joinpath("missing", folder, "x.tif").read_bytes() == b"placeholder"
        if late == "competitor":
            out.mkdir()
            (out / "keep").write_bytes(b"another writer")
            before[out.relative_to(tmp_path)] = None
            before[(out / "keep").relative_to(tmp_path)] = b"another writer"
        else:
            changed = {"fixture": fixture, "marked": marked, "stage": source}[late]
            changed.write_bytes(b"changed during planning")
            before[changed.relative_to(tmp_path)] = changed.read_bytes()

    monkeypatch.setattr(plan.recover, "dataset", lambda *args: ({}, manifest, plan.STAGE))
    monkeypatch.setattr(ledger, "check_schema", lambda *args, **kw: None)
    monkeypatch.setattr(ledger, "check_points", lambda *args, **kw: None)
    monkeypatch.setattr(plan.inventory, "inventory", fake_inventory)
    monkeypatch.setattr(plan, "capture", lambda *args: {})
    monkeypatch.setattr(plan, "proposal", lambda *args: {"additions": [{"folder": folder}]})
    monkeypatch.setattr(plan.recover, "check_result", intervene)
    refused(inputs)
    assert out.exists() if late == "competitor" else b"changed during planning" in before.values()
    assert files(tmp_path) == before
