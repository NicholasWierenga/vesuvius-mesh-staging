"""Identity and lineage checks on synthetic, local records only."""
from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid5

import pytest

import stage_tifxyz as stage
from mesh_reuse import match


NS = "30fd34b9-0602-41e1-8631-3be2d61f0332"
OTHER = "3ce38ae0-fe53-4793-aafe-84a507c169d3"
CANONICAL = "94e3e2d0-c45b-49a1-a298-148985a2594b"
SECOND = "101c46d5-83cd-4d2a-8d8f-2ae25d66be9c"
VOLUME = "20410607121500"
FOLDER = "20410608093000-on-20410607121500-demo.tifxyz"
OTHER_FOLDER = "20410609093000-on-20410607121500-demo.tifxyz"


def derived(key, namespace=NS):
    return str(uuid5(UUID(namespace), "patch:" + key))


def requested(folder=FOLDER, canonical=None):
    return dict(folder=folder, source_uuid=canonical or stage.PLACEHOLDER,
                action="preserved" if canonical else "derived",
                uuid=canonical or derived(folder))


def stored(uid, source=None, name=Path(FOLDER).stem):
    return dict(uuid=uid, name=name, source={} if source is None else source)


def direct(key, namespace=NS):
    return stored(derived(key, namespace),
                  {"uuid_derivation": {"namespace": namespace, "name": "patch:" + key}})


@pytest.mark.parametrize("obj,row,prior,reason", [
    (stored(derived(FOLDER)), requested(), None, "staged"),
    (stored(CANONICAL), requested(canonical=CANONICAL), None, "staged"),
    (direct(FOLDER), requested(), None, "folder-key"),
    (stored(CANONICAL), requested(), requested(canonical=CANONICAL), "prior-canonical"),
    (stored(CANONICAL), requested(canonical=CANONICAL),
     requested(canonical=CANONICAL), "prior-canonical"),
])
def test_accepted_owner_proofs(obj, row, prior, reason):
    original = deepcopy((obj, row, prior))
    assert match.identity(obj, row, prior, NS) == reason
    assert (obj, row, prior) == original


@pytest.mark.parametrize("obj", [
    direct(stage.PLACEHOLDER),
    direct(FOLDER, OTHER),
    direct(stage.PLACEHOLDER, OTHER),
    direct(Path(FOLDER).stem),
    direct(OTHER_FOLDER),
    stored(derived(FOLDER), direct(stage.PLACEHOLDER)["source"]),
    stored(derived(stage.PLACEHOLDER)),
    stored(CANONICAL),
])
def test_cannot_guess_an_unproven_or_misderived_owner(obj):
    with pytest.raises(ValueError):
        match.identity(obj, requested(), None, NS)


@pytest.mark.parametrize("row", [requested(), requested(canonical=CANONICAL)])
def test_conflicting_fresh_source_key_cannot_take_the_staged_fast_path(row):
    broken = dict(row, source_uuid=SECOND)
    with pytest.raises(ValueError):
        match.identity(stored(broken["uuid"]), broken, None, NS)


def test_swapping_namespace_cannot_reuse_staged_derivation():
    with pytest.raises(ValueError):
        match.identity(stored(derived(FOLDER)), requested(), None, OTHER)


@pytest.mark.parametrize("changes", [
    {"source_uuid": SECOND},
    {"source_uuid": stage.PLACEHOLDER},
    {"folder": OTHER_FOLDER},
    {"action": "derived"},
])
def test_contradictory_prior_canonical_receipt(changes):
    prior = requested(canonical=CANONICAL)
    prior.update(changes)
    with pytest.raises(ValueError):
        match.identity(stored(CANONICAL), requested(), prior, NS)


def test_different_genuine_canonical_ids_must_not_be_reconciled():
    prior = requested(canonical=CANONICAL)
    fresh = requested(canonical=SECOND)
    with pytest.raises(ValueError):
        match.identity(stored(CANONICAL), fresh, prior, NS)
    with pytest.raises(ValueError):
        match.identity(stored(SECOND), fresh, prior, NS)


def test_native_derivation_is_not_evidence_of_a_preserved_canonical_prior():
    # Even when the IDs coincide, a derivation record contradicts this claimed provenance.
    obj = direct(FOLDER)
    with pytest.raises(ValueError):
        match.identity(obj, requested(), requested(canonical=obj["uuid"]), NS)


def test_native_derivation_cannot_substitute_for_a_new_canonical_id():
    with pytest.raises(ValueError):
        match.identity(direct(FOLDER), requested(canonical=CANONICAL), None, NS)


def test_repeated_native_title_cannot_reuse_one_request_twice(tmp_path, monkeypatch):
    # The name uniqueness check is at the batch boundary. Isolate that check
    # from TIFF decoding by supplying a consistent first comparison.
    sig = {"ordered_xyz_sha256": "a" * 64}
    first = stored(derived(FOLDER))
    first.update(coordinates={"volume_uuid": VOLUME, "scale_factor": 1}, signature=sig,
                 channels=[], mark_sha256=None, geometry_revision=CANONICAL, object_revision=SECOND)
    first_vote = dict(sig, name=first["name"], uuid_derivation=None, mark_nonzero=0)
    calls = []

    def witness(*args, **kwargs):
        calls.append(kwargs["expected_uuid"])
        return first_vote

    monkeypatch.setattr(match, "compare_export", witness)
    target = dict(rows={FOLDER: requested()}, prior={}, namespace=NS, mark_owner=None,
                  originals=tmp_path / "sources", signatures={FOLDER: sig}, volume=VOLUME)
    # A different owner with the same display name is still ambiguous.
    other = direct(stage.PLACEHOLDER)
    with pytest.raises(ValueError, match="repeated native title"):
        match.select(target, tmp_path / "exports", {"objects": [first, other]})
    assert calls == [first["uuid"]]


def test_missing_owner_from_prior_cannot_be_reissued_as_new(tmp_path):
    target = dict(rows={FOLDER: requested()}, prior={FOLDER: requested(canonical=CANONICAL)},
                  namespace=NS)
    with pytest.raises(ValueError, match="absent"):
        match.select(target, tmp_path, {"objects": []})
