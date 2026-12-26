"""Offline policy checks. No stores, export files or native tools required."""

from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid5

import pytest
from marked139 import guard
from recovery139 import recover

NS = UUID("92f90373-5de6-48f0-860d-a5b35027df1a")
OWNER = str(uuid5(NS, "patch:output_tifxyz"))
OTHER = str(uuid5(NS, "patch:" + guard.FOLDER))
MARK = "68d2ac436d9832a7c4e6e1df8d9453bb27767e8a6ad068ab317116b106660f30"
WRONG = "0" * 64


def test_explicit_approval_only():
    guard.approved(OWNER, MARK)
    with pytest.raises(TypeError):
        guard.select_marked({}, {}, {})
    for owner, digest in (
        (OTHER, MARK),
        (None, MARK),
        (OWNER, None),
        (OWNER, WRONG),
        (OWNER, MARK.upper()),
    ):
        with pytest.raises(ValueError):
            guard.select_marked({}, {}, {}, owner=owner, mark_sha256=digest)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"namespace": OTHER}, "batch"),
        ({"stage_sha256": WRONG}, "batch"),
        ({"reader": "schema22"}, "export"),
        ({"export": {"mark_sha256": WRONG}}, "mark bytes"),
        ({"export": {"ordered_xyz_sha256": WRONG}}, "mark bytes"),
        ({"export": {"shape_yx": [331, 354]}}, "mark bytes"),
        ({"export": {"mark_nonzero": 41.0}}, "mark bytes"),
        ({"export": {"mark_nonzero": 40}}, "mark bytes"),
        ({"position": {"generation": "foreign"}}, "lineage"),
        ({"position": {"store": "other"}}, "lineage"),
    ],
)
def test_preconditions_before_reading_objects(changes, message):
    # Only headers are supplied. Rejection must happen before reading any rows.
    parent = {
        "namespace": str(NS),
        "stage_sha256": guard.STAGE,
        "position": {"store": "synthetic", "generation": "initial"},
    }
    child = deepcopy(parent)
    child["reader"] = "cli"
    child["export"] = {
        "mark_sha256": MARK,
        "ordered_xyz_sha256": guard.GRID,
        "shape_yx": [354, 331],
        "mark_nonzero": 41,
    }
    for key, value in changes.items():
        if isinstance(value, dict):
            child[key].update(value)
        else:
            child[key] = value
    with pytest.raises(ValueError, match=message):
        guard.select_marked(parent, child, {}, owner=OWNER, mark_sha256=MARK)


def test_approval_never_relaxes_the_ordinary_planner():
    geom = str(uuid5(NS, "synthetic revision"))
    meta = {
        "coordinates": recover.FRAME.copy(),
        "source": {"uuid_derivation": {"namespace": str(NS), "name": "patch:output_tifxyz"}},
    }
    points = {"shape": [354, 331, 3], "dtype": "<f4", "byte_length": 1406088, "sha256": guard.GRID}
    row = {
        "uuid": OWNER,
        "geometry_revision": geom,
        **meta,
        "record": {
            "name": Path(guard.FOLDER).stem,
            "storage_kind": "sqlite",
            "storage_ref": geom,
            "meta": meta,
        },
        "arrays": {"points": points},
        "signature": {"channels": {}, "shape_yx": [354, 331], "ordered_xyz_sha256": guard.GRID},
    }
    recover.check_surface(row, guard.FOLDER, NS, OWNER)
    mark = {"shape": [354, 331], "dtype": "|u1", "sha256": MARK}
    row["arrays"]["mark"] = {**mark, "byte_length": 117174}
    row["signature"]["channels"]["mark"] = mark
    saved = deepcopy(row)
    guard.approved(OWNER, MARK)
    with pytest.raises(ValueError, match="auxiliary"):
        recover.check_surface(row, guard.FOLDER, NS, OWNER)
    assert row == saved
