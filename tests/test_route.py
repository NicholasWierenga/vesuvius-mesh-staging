"""Literal route controls. No helper execution, TIFF pixels, native tool or store."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
from uuid import UUID, uuid5

import pytest

from ink_owner import channel_checks as cc, contract


NS = UUID("6f0c1d52-3b1e-5e7a-9f43-5e9a1c0b7d21")
CATALOG = "f60c5fdf-4d87-5df2-ab3f-7f71b40ce342"
SHORT = "31d4619f-0769-54cd-bd5d-712dc055b195"
STAGED = "8f6f1eef-fdf0-5bba-9b20-4f5230fd9783"
SAMPLE = b"earlier inert test payload"
PIN = "ink_reader_v3=" + sha256(SAMPLE).hexdigest()


def helper_key(parent, leaf):
    # Kwon's placeholder branch depends on the immediate input parent and
    # literal leaf. Neither the work directory nor --store-uuid contributes.
    return str(uuid5(NS, f"{parent}/{leaf}/output_tifxyz"))


@pytest.mark.parametrize("owner", [CATALOG, SHORT])
def test_literal_input_and_output_stem(owner, tmp_path):
    parent, leaf = contract.ROUTES[owner]
    assert helper_key(parent, leaf) == owner
    assert helper_key(parent.upper(), leaf) != owner
    assert helper_key(parent, leaf + "-store") != owner
    title = Path(leaf + "-store").stem
    assert title == cc.OWNERS[owner][1]
    native = dict(uuid=owner, type="seg", format="tifxyz", scale=[.05, .05],
                  segment_ink_source_uuid="output_tifxyz", name=title,
                  coordinates=dict(volume_uuid=cc.VOLUME, scale_factor=1),
                  tiff_dimensions=[238, 211], bbox=[[1, 1, 1], [2, 2, 2]])
    path = tmp_path/"meta.json"
    path.write_text(json.dumps(native))
    assert cc._meta(tmp_path, owner, True)["name"] == title
    native["name"] = cc.OWNERS[SHORT if owner == CATALOG else CATALOG][1]
    path.write_text(json.dumps(native))
    with pytest.raises(ValueError):
        cc._meta(tmp_path, owner, True)


@pytest.fixture
def earlier(tmp_path, monkeypatch):
    # Isolate receipt and path checks. All fake files contain inert bytes.
    root = tmp_path/"work"/(cc.SOURCE + "-store")
    root.mkdir(parents=True)
    meta = dict(uuid=CATALOG, type="seg", format="tifxyz", scale=[.05, .05],
                bbox=[[1, 1, 1], [2, 2, 2]], segment_ink_source_uuid="output_tifxyz")
    (root/"meta.json").write_text(json.dumps(meta))
    (root/"ink_reader_v3.tif").write_bytes(SAMPLE)
    pins = {}
    for axis in "xyz":
        path = root/(axis+".tif")
        path.write_bytes(axis.encode())
        pins[path.name] = sha256(path.read_bytes()).hexdigest()
    monkeypatch.setattr(cc, "XYZ_SHA256", pins)
    monkeypatch.setattr(cc, "_plane", lambda path, *_: memoryview(path.read_bytes()))
    return root, contract.create(root, CATALOG, [PIN])


def test_moved_input_and_dual_targets(earlier):
    root, receipt = earlier
    # In the dual-target control the store write still targets the earlier
    # owner explicitly. The new store-folder metadata has a different owner.
    directory_owner = helper_key("renamed-parent", cc.SOURCE)
    assert directory_owner == "f50d16e9-dfbf-5d11-bf4e-5b5b6098e50e"
    path = root/"meta.json"
    path.write_text(json.dumps(dict(json.loads(path.read_bytes()), uuid=directory_owner)))
    with pytest.raises(ValueError):
        contract.validate(root, receipt)
    for claim in (directory_owner, CATALOG, SHORT, STAGED):
        with pytest.raises(ValueError):
            contract.create(root, claim, [PIN])


def test_moved_output_is_distinct_from_recomputed_input(earlier, tmp_path):
    root, receipt = earlier
    copied = shutil.copytree(root, tmp_path/"archive"/root.name)
    assert contract.validate(copied, receipt) == contract.validate(root, receipt)
    (copied/"ink_reader_v3.tif").write_bytes(SAMPLE[::-1])
    # Same folder, filename and metadata. Neither reuse of the old receipt
    # nor recalculation of container hashes can authorize changed pixels.
    with pytest.raises(ValueError):
        contract.validate(copied, receipt)
    with pytest.raises(ValueError):
        contract.create(copied, CATALOG, [PIN])
