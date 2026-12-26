"""Admission rules for the separate synthetic-mark demonstration.

Only for inventories captured by this package in its own closed scratch area.
These checks do not authenticate an operator's arbitrary receipt or history.
"""
from pathlib import Path

from recovery139 import recover, verify
from .marked_db22 import validate_transition


NAMESPACE = "92f90373-5de6-48f0-860d-a5b35027df1a"
OWNER = "7a305006-d468-5464-ac90-f703c92709a7"
FOLDER = "20250108000000-on-20250728140407-9.362um-t2.tifxyz"
GRID = "091b4a8648658527f7720a65f8813fd71b16fe2d18debad739b5c579b88e5257"
MARK = "68d2ac436d9832a7c4e6e1df8d9453bb27767e8a6ad068ab317116b106660f30"
STAGE = "eaef6f75abfa10d277747c582677abedfa3765e1e3ffbb0171fca722ee17670d"
SHAPE = [354,331]
MARK_INFO = dict(dtype="|u1", shape=SHAPE, sha256=MARK)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def approved(owner, mark_sha256):
    require(owner == OWNER and mark_sha256 == MARK,
            "expected the explicit w025 owner and synthetic mark digest")


def select_marked(before, marked, desired, *, owner, mark_sha256):
    """Check the bare parent, marked child and any completed 36-only retry."""
    approved(owner, mark_sha256)
    for doc in (before, marked):
        require(doc["namespace"] == NAMESPACE and doc["stage_sha256"] == STAGE,
                "not the registered reference batch")
    require(marked["reader"] == "cli", "native mark export is required")
    require(verify.canonical(marked["export"]) == verify.canonical(dict(mark_sha256=MARK, ordered_xyz_sha256=GRID,
                                      shape_yx=SHAPE, mark_nonzero=41)),
            "expected the original owner, XYZ and all mark bytes")
    start, now = before["position"], marked["position"]
    require((start["store"],start["generation"]) == (now["store"],now["generation"]),
            "wrong snapshot lineage")
    bare, old_edges = verify.inventory(before)
    present, current_edges = verify.inventory(marked)
    require(len(bare) == 2424 and len(old_edges) == 51 and set(bare) <= set(present),
            "the original 2,423 collection and 51 contact fixture is required")
    require(set(current_edges) == set(old_edges), "link membership changed")
    for ident, edge in old_edges.items():
        require(edge["applicable"] is True and edge["kind"] == "point-surface"
                and edge["record"]["approval_state"] == "pending"
                and owner in (edge["a"],edge["b"])
                and verify.canonical(edge) == verify.canonical(current_edges[ident]),
                "a prior contact, anchor, owner or applicability changed")
    for ident, obj in bare.items():
        if ident != owner:
            require(obj["kind"] == "point_collection"
                    and verify.canonical(obj) == verify.canonical(present[ident]),
                    "point collection, its payload or revision changed")
    retained, missing = recover.select(before, desired, NAMESPACE)
    require(len(retained)==1 and retained[0]["folder"]==FOLDER and retained[0]["uuid"]==owner
            and len(missing)==36, "expected a single original w025 survivor")
    keys = {s["uuid"] for s in desired.values()} | {owner}
    verify.reservations(before,bare,keys)
    verify.reservations(marked,present,keys)

    original, current = bare[owner], present[owner]
    validate_transition(original,current)
    history = current["mark_history"]
    require(set(original["record"]["meta"]) == {"coordinates", "source"},
            "unexpected metadata on the original owner")
    require(original["reference"]["version"]==2 and current["reference"]["version"]==3,
            "expected a single post-contact channel operation")
    require(current["record"]["name"] == Path(FOLDER).stem and
            current["record"]["approval_state"] == "pending" and
            current["geometry_revision"] != original["geometry_revision"],
            "unexpected marked surface revision")
    for key in ("source", "coordinates", "geometry_attributes", "persisted_surface"):
        require(verify.canonical(original[key]) == verify.canonical(current[key]),
                "retained surface attributes changed")
    require(history["before_geometry_revision"] == original["geometry_revision"]
            and history["before_object_revision"] == original["object_revision"]
            and history["before_reference"] == original["reference"]
            and history["before_record_sha256"] == original["record_sha256"]
            and history["mark_commit_sequence"] == start["commit_sequence"]+1
            and history["mark_geometry_revision"] == current["geometry_revision"]
            and history["mark_object_revision"] == current["object_revision"],
            "mark-only ancestry not proven")
    sig = original["signature"]
    require(sig["ordered_xyz_sha256"] == GRID and sig["shape_yx"] == SHAPE and not sig["channels"],
            "wrong original XYZ or pre-existing channel")
    expected = dict(sig, channels={"mark": MARK_INFO})
    require(verify.canonical(current["signature"]) == verify.canonical(expected)
            and verify.canonical(current["arrays"]) == verify.canonical({"points":original["arrays"]["points"],
                                      "mark":dict(MARK_INFO,byte_length=117174)}),
            "unexpected mark or changes to the surface payload")

    proposed = {m["uuid"]:m for m in missing}
    added = set(present)-set(bare)
    require(added == set() or added == set(proposed), "incomplete, unplanned or duplicate retry")
    require(now["commit_sequence"] == start["commit_sequence"]+1+len(added),
            "unexplained transaction between snapshots")
    require(sorted(present[k]["record"]["commit_sequence"] for k in added)
            == list(range(history["mark_commit_sequence"]+1, now["commit_sequence"]+1)),
            "expected consecutive surface additions")
    for ident in added:
        row = proposed[ident]
        obj = present[ident]
        require(obj["kind"] == "surface" and obj["signature"] == row["signature"]
                and obj["reference"]["version"] == obj["record"]["version"] == 1
                and set(obj["record"]["meta"]) == {"coordinates", "source"}
                and obj["source"] == {} and obj["coordinates"] == row["coordinates"]
                and obj["record"]["name"] == Path(row["folder"]).stem,
                "new surface outside the exact 36")
        retained.append(dict(folder=row["folder"],uuid=ident,staged_uuid=ident))
    return sorted(retained,key=lambda r:r["folder"]), ([] if added else missing)

