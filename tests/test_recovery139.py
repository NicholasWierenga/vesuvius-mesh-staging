"""Synthetic recovery plans. No database, mesh downloads or native bindings."""

import hashlib
import json
import uuid
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from recovery139.recover import select

NS = "92f90373-5de6-48f0-860d-a5b35027df1a"
OTHER = "69c0a412-f67a-4c5d-88ce-0c699586bc31"
VOLUME = "20250728140407"
LEGACY = "7a305006-d468-5464-ac90-f703c92709a7"
FIRST = "901dec83-706c-525f-87fe-e9215359e7be"
FRAME = {"volume_uuid": VOLUME, "scale_factor": 1}
DERIVED = {"namespace": NS, "name": "patch:output_tifxyz"}


def uid(key, namespace=NS):
    return str(uuid.uuid5(uuid.UUID(namespace), key))


def folder(i):
    return f"{20250108000000 + i:014d}-on-{VOLUME}-9.362um-t2.tifxyz"


def canonical(i):
    return uid("patch:" + folder(i))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest_json(doc):
    return sha(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())


def grid(i):
    row, col = np.indices((4, 6), dtype=np.float32)
    xyz = np.stack([200 + i * 50 + col * 4, 300 + row * 4, 500 + col * row / 4], axis=-1)
    xyz[0, 1] = -1
    return xyz.astype("<f4")


def signature(xyz):
    # The stored points include missing triples in grid order. The staging
    # duplicate guard hashes only sorted valid points, so a reversal keeps it.
    valid = xyz[xyz[..., 2] > 0]
    order = np.lexsort((valid[:, 2], valid[:, 1], valid[:, 0]))
    return {
        "shape_yx": list(xyz.shape[:2]),
        "scale": [float(np.float32(0.05))] * 2,
        "ordered_xyz_sha256": sha(xyz.tobytes()),
        "geometry_sha256": sha(valid[order].tobytes()),
        "channels": {},
    }


@pytest.fixture
def desired():
    # Candidate iteration order must not dictate the import list.
    return {
        folder(i): {"uuid": canonical(i), "signature": signature(grid(i)), "coordinates": FRAME.copy()}
        for i in reversed(range(37))
    }


def revision(identity, deleted=False):
    return {
        "object_uuid": identity,
        "store": OTHER,
        "generation": NS,
        "version": 1,
        "deleted": deleted,
        "geometry_revision": None if deleted else uid("geometry:" + identity),
    }


def reference(identity, key="object"):
    return {key: identity, "store": OTHER, "generation": NS, "version": 1}


def surface(i, legacy=False, *, identity=None, xyz=None):
    name = Path(folder(i)).stem
    identity = identity or (LEGACY if legacy else canonical(i))
    sig = signature(grid(i) if xyz is None else xyz)
    geom = uid("geometry:" + identity)
    source = {"uuid_derivation": DERIVED.copy()} if legacy else {}
    meta = {"coordinates": FRAME.copy(), "source": source}
    record = {
        "uuid": identity,
        "kind": "surface",
        "name": name,
        "storage_kind": "sqlite",
        "storage_ref": geom,
        "retired": False,
        "lifecycle_epoch": uid("epoch:" + identity),
        "version": 1,
        "version_generation": NS,
        "version_store": OTHER,
        "meta": meta,
        "surface": {
            "grid_width": sig["shape_yx"][1],
            "grid_height": sig["shape_yx"][0],
            "scale": sig["scale"].copy(),
        },
    }
    points = {
        "dtype": "<f4",
        "shape": [*sig["shape_yx"], 3],
        "sha256": sig["ordered_xyz_sha256"],
        "byte_length": 4 * 6 * 3 * 4,
    }
    return {
        "uuid": identity,
        "kind": "surface",
        "retired": False,
        "record": record,
        "source": source,
        "coordinates": meta["coordinates"],
        "reference": reference(identity),
        "record_sha256": digest_json(record),
        "meta_sha256": digest_json(meta),
        "geometry_revision": geom,
        "geometry_sha256": sig["geometry_sha256"],
        "shape_yx": sig["shape_yx"],
        "scale": sig["scale"],
        "xyz_count": 23,
        "arrays": {"points": points},
        "geometry_attributes": {"scale": [0.05, 0.05]},
        "signature": sig,
    }


def inventory(*items):
    reserved = {canonical(i): None for i in range(37)}
    reserved[LEGACY] = None
    for item in items:
        if item["uuid"] in reserved:
            reserved[item["uuid"]] = revision(item["uuid"])
        record = item["record"]
        record.setdefault("retired", item["retired"])
        record.setdefault("meta", {})
        item.setdefault("reference", reference(item["uuid"]))
        item.setdefault("arrays", {})
        item.setdefault("signature", None)
        item.setdefault("coordinates", {})
        item.setdefault("source", {})
        item.setdefault("geometry_revision", uid("geometry:" + item["uuid"]))
        item["record_sha256"] = digest_json(record)
        item["meta_sha256"] = digest_json(record["meta"])
    return {
        "schema_version": 1,
        "namespace": NS,
        "snapshot_sha256": sha(b"synthetic snapshot"),
        "stage_sha256": sha(b"synthetic stage"),
        "position": {"store": OTHER, "generation": NS, "commit_sequence": 41},
        "objects": list(items),
        "relationships": [],
        "reserved": reserved,
    }


def run(inv, desired, namespace=NS):
    before = deepcopy((inv, desired))
    try:
        return select(inv, desired, namespace)
    finally:
        assert (inv, desired) == before


def refused(inv, desired, namespace=NS):
    with pytest.raises(ValueError):
        run(inv, desired, namespace)


def expected(desired, present):
    retained = [
        {"folder": folder(i), "uuid": present[i], "staged_uuid": canonical(i)} for i in sorted(present)
    ]
    additions = [{"folder": folder(i), **desired[folder(i)]} for i in range(37) if i not in present]
    return retained, additions


@pytest.mark.parametrize("survivor", [0, 18, 36])
def test_partial_then_complete_and_repeat(desired, survivor):
    assert uid("patch:output_tifxyz") == LEGACY
    assert canonical(0) == FIRST
    old = surface(survivor, legacy=True)
    inv = inventory(old)
    retained, additions = run(inv, desired)
    assert (retained, additions) == expected(desired, {survivor: LEGACY})
    assert len(additions) == 36
    assert canonical(survivor) not in {r["uuid"] for r in additions}
    assert run(inv, desired) == (retained, additions)

    # Simulate only the planned new identities, retaining the actual old UUID.
    indexes = {canonical(i): i for i in range(37)}
    complete = inventory(*[surface(indexes[a["uuid"]]) for a in reversed(additions)], old)
    present = {i: LEGACY if i == survivor else canonical(i) for i in range(37)}
    assert run(complete, desired) == expected(desired, present)
    assert run(complete, desired)[1] == []


def test_complete_canonical_set_and_duplicate_38th(desired):
    all_staged = [surface(i) for i in reversed(range(37))]
    assert run(inventory(*all_staged), desired) == expected(desired, {i: canonical(i) for i in range(37)})
    for extra in (surface(0, legacy=True), surface(18), surface(36, identity=OTHER)):
        refused(inventory(*all_staged, extra), desired)


def test_mixed_survivors_and_two_pending_point_contacts(desired):
    target = surface(17, legacy=True)
    collection = uid("point_collection:synthetic:4")
    pcl = {
        "uuid": collection,
        "kind": "point_collection",
        "retired": False,
        "record": {"uuid": collection, "kind": "point_collection", "name": "synthetic"},
    }
    inv = inventory(surface(33), pcl, target, surface(0))
    for point in (51, 52):
        key = uid(f"edge:{point}")
        record = {
            "uuid": key,
            "a": collection,
            "b": LEGACY,
            "kind": "attachment",
            "status": "pending",
            "meta": {"detector": {"name": "point-collection-surface"}},
            "a_anchor": {"points": [{"array": "point_ids", "index": [point]}]},
            "b_anchor": {"position": [1050, 300, 500]},
        }
        inv["relationships"].append(
            {
                "uuid": key,
                "kind": "attachment",
                "a": collection,
                "b": LEGACY,
                "record": record,
                "record_sha256": digest_json(record),
                "meta_sha256": digest_json(record["meta"]),
                "reference": reference(key, "relationship"),
                "a_reference": reference(collection),
                "b_reference": reference(LEGACY),
                "a_geometry_revision": pcl["geometry_revision"],
                "b_geometry_revision": target["geometry_revision"],
                "applicable": True,
            }
        )
    assert run(inv, desired) == expected(desired, {0: FIRST, 17: LEGACY, 33: canonical(33)})


def test_wrong_namespace_or_legacy_provenance(desired):
    refused(inventory(surface(0, legacy=True)), desired, OTHER)
    refused(inventory(surface(1, identity=uid("patch:" + folder(1), OTHER))), desired)
    for derivation in (None, {**DERIVED, "namespace": OTHER}, {**DERIVED, "name": "patch:else"}):
        old = surface(0, legacy=True)
        old["source"].clear()
        if derivation:
            old["source"]["uuid_derivation"] = derivation
        refused(inventory(old), desired)
    staged = surface(0)
    staged["source"]["uuid_derivation"] = DERIVED.copy()
    refused(inventory(staged), desired)


@pytest.mark.parametrize("legacy", [False, True])
def test_exact_name_and_identity_required(desired, legacy):
    name = Path(folder(0)).stem
    for alias in (name.upper(), "２" + name[1:], name + ".tifxyz", Path(folder(1)).stem):
        item = surface(0, legacy=legacy)
        item["record"]["name"] = alias
        refused(inventory(item), desired)
    refused(inventory(surface(0, legacy=legacy, identity=uid("patch:" + name))), desired)
    refused(inventory(surface(0, legacy=legacy, identity=canonical(1))), desired)


@pytest.mark.parametrize("legacy", [False, True])
def test_geometry_does_not_override_mismatches(desired, legacy):
    xyz = grid(0)
    flipped = surface(0, legacy, xyz=xyz[:, ::-1])
    assert flipped["signature"]["geometry_sha256"] == desired[folder(0)]["signature"]["geometry_sha256"]
    assert (
        flipped["signature"]["ordered_xyz_sha256"] != desired[folder(0)]["signature"]["ordered_xyz_sha256"]
    )
    refused(inventory(flipped), desired)
    changed = xyz.copy()
    changed[2, 3, 0] += 0.25
    refused(inventory(surface(0, legacy, xyz=changed)), desired)
    refused(inventory(surface(0, legacy, xyz=grid(1))), desired)
    for field, value in (("volume_uuid", "20250728140408"), ("scale_factor", 2)):
        item = surface(0, legacy)
        item["coordinates"][field] = value
        refused(inventory(item), desired)
    item = surface(0, legacy)
    item["signature"]["scale"] = [1.0, 1.0]
    refused(inventory(item), desired)


def test_ambiguous_target_and_extra_existing_marks(desired):
    ambiguous = deepcopy(desired)
    ambiguous[folder(1)]["signature"] = deepcopy(ambiguous[folder(0)]["signature"])
    refused(inventory(surface(0, legacy=True)), ambiguous)
    mark = {"dtype": "|u1", "shape": [4, 6], "sha256": sha(bytes(range(24)))}
    for legacy in (False, True):
        item = surface(0, legacy)
        item["signature"]["channels"]["mark"] = mark.copy()
        item["arrays"]["mark"] = {**mark, "byte_length": 24}
        refused(inventory(item), desired)


def test_retired_deleted_and_other_identity_conflicts(desired):
    retired = surface(0)
    retired["record"]["retired"] = retired["retired"] = True
    refused(inventory(retired), desired)
    old = surface(0, legacy=True)
    for identity in (FIRST, canonical(36)):
        inv = inventory(old)
        inv["reserved"][identity] = revision(identity, deleted=True)
        refused(inv, desired)
    for identity in (FIRST, LEGACY, canonical(36)):
        owner = {
            "uuid": identity,
            "kind": "point_collection",
            "retired": False,
            "record": {"uuid": identity, "kind": "point_collection"},
        }
        refused(inventory(old, owner), desired)
    inv = inventory(old)
    inv["reserved"][LEGACY] = None
    refused(inv, desired)


@pytest.mark.parametrize(
    "issue",
    ["remote", "wrong_revision", "stale_points", "scale_flag", "extra_mask", "dangling", "no_reservation"],
)
def test_incomplete_or_unverifiable_evidence(desired, issue):
    item = surface(4, legacy=True)
    if issue == "remote":
        item["record"]["storage_kind"] = "file"
    elif issue == "wrong_revision":
        item["record"]["storage_ref"] = uid("stale")
    elif issue == "stale_points":
        item["arrays"]["points"]["sha256"] = sha(grid(4)[:, ::-1].tobytes())
    elif issue == "scale_flag":
        item["coordinates"]["scale_factor"] = True  # Equal to 1 in Python, invalid as a scale.
    elif issue == "extra_mask":
        item["arrays"]["valid"] = {
            "dtype": "|u1",
            "shape": [4, 6],
            "sha256": sha(bytes([255]) * 24),
            "byte_length": 24,
        }
    inv = inventory(item)
    if issue == "dangling":
        inv["relationships"].append({"a": LEGACY, "b": uid("unlisted collection")})
    elif issue == "no_reservation":
        del inv["reserved"][canonical(36)]
    refused(inv, desired)
