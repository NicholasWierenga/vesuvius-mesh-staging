"""Offline integrity tests for synthetic surface-export bundles and publication."""
from hashlib import sha256
import json
from uuid import UUID, uuid5

import numpy as np
import pytest
import tifffile

from mesh_reuse import common


NS = UUID("23afd607-d63d-482e-b104-578928fa9844")


def digest(raw):
    return sha256(raw).hexdigest()


def write_receipt(root, doc):
    raw = (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode()
    (root / "capture.json").write_bytes(raw)
    return digest(raw)


def bundle(root, label):
    """Only the capture fields required for verification. No store or native CLI."""
    root.mkdir()
    pos = dict(store=str(uuid5(NS, label)), generation=str(uuid5(NS, "generation")), commit_sequence=2)
    objects = []
    for k in (1, 2):
        uid = str(uuid5(NS, f"patch:surface-{k}.tifxyz"))
        folder = root / (uid + ".tifxyz")
        folder.mkdir()
        meta = dict(type="seg", format="tifxyz", uuid=uid, name=f"surface-{k}", scale=[1, 1],
                    coordinates=dict(volume_uuid="20401201000000", scale_factor=1))
        (folder / "meta.json").write_text(json.dumps(meta), encoding="utf8")
        y, x = np.indices((4, 6), dtype=np.float32)
        for axis, grid in zip("xyz", (x + k*10, y + 8, x + y + 12)):
            tifffile.imwrite(folder / (axis + ".tif"), grid, metadata=None)
        hashes = {f.name: digest(f.read_bytes()) for f in folder.iterdir()}
        ref = dict(store=pos["store"], generation=pos["generation"], object=uid, version=1)
        objects.append(dict(id=k, uuid=uid, name=meta["name"], kind="surface",
                            reference=ref, export_files=hashes))
    doc = dict(format="surface-v1-villa-54e1f07", snapshot_sha256=digest(label.encode()),
               objects=objects, position=pos)
    return doc, write_receipt(root, doc)


def snapshot(root):
    return {p.relative_to(root): digest(p.read_bytes()) if p.is_file() else None
            for p in root.rglob("*")}


def test_intact_capture_and_mixed_pins(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    left, first = bundle(a, "first")
    right, second = bundle(b, "second")
    before = snapshot(tmp_path)
    assert common.checked_bundle(a, first, left["snapshot_sha256"]) == left
    assert common.checked_bundle(b, second, right["snapshot_sha256"]) == right
    # Even identical exported geometry cannot authorize a different receipt or snapshot.
    with pytest.raises(ValueError):
        common.checked_bundle(a, second, left["snapshot_sha256"])
    with pytest.raises(ValueError):
        common.checked_bundle(a, first, right["snapshot_sha256"])
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("edit", ["receipt", "missing_export", "extra_export", "unclaimed_file",
                                   "extra_channel", "missing_plane", "changed_plane", "rewritten_hashes"])
def test_bundle_refuses_drift_without_repair(tmp_path, edit):
    root = tmp_path / "capture"
    doc, pin = bundle(root, "original")
    first = doc["objects"][0]
    folder = root / (first["uuid"] + ".tifxyz")
    path = folder / "x.tif"
    if edit == "receipt":
        # A different byte stream with identical parsed metadata is still a stale receipt.
        with (root / "capture.json").open("ab") as f:
            f.write(b" ")
    elif edit == "missing_export":
        folder.rename(tmp_path / "aside")
    elif edit == "extra_export":
        (root / (str(uuid5(NS, "extra")) + ".tifxyz")).mkdir()
    elif edit == "unclaimed_file":
        (root / "unclaimed.txt").write_bytes(b"unexpected")
    elif edit == "extra_channel":
        tifffile.imwrite(folder / "mark.tif", np.zeros((4, 6), dtype=np.uint8), metadata=None)
    elif edit == "missing_plane":
        path.unlink()
    else:
        tifffile.imwrite(path, np.ones((4, 6), dtype=np.float32), metadata=None)
        if edit == "rewritten_hashes":
            first["export_files"]["x.tif"] = digest(path.read_bytes())
            write_receipt(root, doc)  # deliberately retain the external pin
    before = snapshot(tmp_path)
    with pytest.raises((ValueError, FileNotFoundError)):
        common.checked_bundle(root, pin, doc["snapshot_sha256"])
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("edit", ["repeated_owner", "omitted_owner", "wrong_format", "deceptive_count"])
def test_invalid_roster_even_with_new_receipt(tmp_path, edit):
    root = tmp_path / "capture"
    doc, _ = bundle(root, "original")
    if edit == "wrong_format":
        doc["format"] = "unknown"
    elif edit == "deceptive_count":
        doc["position"]["commit_sequence"] += 1
    else:
        dropped = doc["objects"].pop()
        (root / (dropped["uuid"] + ".tifxyz")).rename(tmp_path / "aside")
        if edit == "repeated_owner":
            doc["objects"].append(dict(doc["objects"][0], id=2))
    pin = write_receipt(root, doc)
    before = snapshot(tmp_path)
    with pytest.raises(ValueError):
        common.checked_bundle(root, pin, doc["snapshot_sha256"])
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("field", ["store", "generation", "object", "version", "sequence", "order",
                                   "boolean_version", "boolean_id"])
def test_mixed_object_reference_or_order_with_fresh_pin(tmp_path, field):
    root = tmp_path / "capture"
    doc, _ = bundle(root, "original")
    first, second = doc["objects"]
    if field == "boolean_version":
        first["reference"]["version"] = True
    elif field == "boolean_id":
        first["id"] = True
    elif field == "sequence":
        second["id"] = 1
    elif field == "order":
        doc["objects"].reverse()
    elif field == "object":
        first["reference"]["object"] = second["uuid"]
    elif field == "version":
        first["reference"]["version"] = 2
    else:
        first["reference"][field] = str(uuid5(NS, "foreign-" + field))
    pin = write_receipt(root, doc)
    before = snapshot(root)
    with pytest.raises(ValueError):
        common.checked_bundle(root, pin, doc["snapshot_sha256"])
    assert snapshot(root) == before


@pytest.mark.parametrize("race", [False, True])
def test_publish_does_not_replace_an_empty_directory(tmp_path, monkeypatch, race):
    prepared, dest = tmp_path / "prepared", tmp_path / "destination"
    prepared.mkdir()
    (prepared / "capture.json").write_bytes(b"candidate")
    existing = []
    original = common.os.path.lexists
    if race:
        # Simulate an empty directory appearing just after the existence test.
        def competing_lookup(path):
            result = original(path)
            if path == dest and not result:
                dest.mkdir()
                existing.append(dest.stat())
            return result
        monkeypatch.setattr(common.os.path, "lexists", competing_lookup)
    else:
        dest.mkdir()
        existing.append(dest.stat())
    with pytest.raises((ValueError, OSError)):
        common.publish(prepared, dest)
    assert len(existing) == 1 and common.os.path.samestat(existing[0], dest.stat())
    assert list(dest.iterdir()) == []
    assert (prepared / "capture.json").read_bytes() == b"candidate"
