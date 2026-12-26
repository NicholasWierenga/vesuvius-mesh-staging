"""No Villa binary, private dataset or existing database is required."""
import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import uuid

import numpy as np
import pytest
import tifffile

from recovery139 import export_check, inventory, recover


NS = "92f90373-5de6-48f0-860d-a5b35027df1a"


@pytest.mark.parametrize("suffix", ["-owner","-wal","-shm","-journal"])
def test_sidecars_block_even_when_empty(tmp_path, suffix):
    snapshot = tmp_path/"copy.vcobj"
    snapshot.write_bytes(b"synthetic")
    shadow = tmp_path/(snapshot.name+suffix)
    shadow.touch()
    with pytest.raises(ValueError):
        inventory.snapshot_stat(snapshot)
    with pytest.raises(ValueError):
        recover.check_snapshot(snapshot, hashlib.sha256(b"synthetic").hexdigest())
    assert snapshot.read_bytes()==b"synthetic" and shadow.read_bytes()==b""


@pytest.mark.parametrize("version,feature", [(21,None),(22,"collection-v1"),(22,"uuid-hash-routing-v1")])
def test_incompatible_sqlite_stops_before_export(tmp_path, version, feature):
    target = tmp_path/"other.vcobj"
    conn = sqlite3.connect(target)
    try:
        conn.execute("PRAGMA application_id=0x56434f42")
        conn.execute(f"PRAGMA user_version={version}")
        conn.execute("CREATE TABLE store_required_features(name TEXT)")
        if feature:
            conn.execute("INSERT INTO store_required_features VALUES(?)", (feature,))
        conn.commit()
    finally:
        conn.close()
    before = target.read_bytes()
    with pytest.raises(ValueError):
        inventory.standalone(target)
    assert target.read_bytes() == before


def test_modified_stage_and_wrong_namespace(tmp_path):
    folder = "sample.tifxyz"
    uid = uuid.uuid5(uuid.UUID(NS),"patch:"+folder)
    data = {"schema_version":1, "namespace":NS,
            "surfaces":[{"folder":folder,"uuid":str(uid),"action":"derived"}]}
    raw = json.dumps(data).encode()
    assert str(uid) in inventory.reserved_keys(raw, NS)
    with pytest.raises(ValueError):
        inventory.reserved_keys(raw, str(uuid.uuid4()))
    (tmp_path/"staging.json").write_bytes(raw)
    with pytest.raises(ValueError):
        recover.dataset(tmp_path, NS)


def test_exported_tiff_mismatch(tmp_path):
    xyz = np.arange(18,dtype="<f4").reshape(2,3,3)
    record = dict(uuid=NS, name="synthetic", tags=[], type="seg", format="tifxyz",
                  tiff_dimensions=[3,2], scale=[.05,.05], coordinates=recover.FRAME)
    (tmp_path/"meta.json").write_text(json.dumps(record))
    arr = dict(dtype="<f4",shape=[2,3,3],byte_length=72,sha256=hashlib.sha256(xyz).hexdigest())
    obj = dict(uuid=NS, record=record, arrays={"points":arr}, coordinates=recover.FRAME,
               geometry_attributes={"scale":record["scale"]})
    for i,k in enumerate("xyz"):
        tifffile.imwrite(tmp_path/(k+".tif"), xyz[...,i].copy(), metadata=None)
    export_check._check_files(tmp_path,obj)
    tifffile.imwrite(tmp_path/"z.tif", xyz[...,2]+1, metadata=None)
    with pytest.raises(ValueError):
        export_check._check_files(tmp_path,obj)


def test_failed_export_does_not_fall_back_or_reuse_temporary_output(tmp_path, monkeypatch):
    file = tmp_path/"temporary.vcobj"
    file.write_bytes(b"synthetic")
    monkeypatch.setattr(export_check.shutil,"which",lambda name: "vc_object_export")
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        assert "--overwrite" not in args
        return SimpleNamespace(returncode=1,stderr="Invalid argument",stdout="")
    monkeypatch.setattr(export_check.subprocess,"run",run)
    with pytest.raises(ValueError, match="native Linux"):
        export_check.check_export(file,[{"kind":"surface","uuid":NS}],tmp_path)
    assert len(calls)==1 and list(tmp_path.iterdir())==[file] and file.read_bytes()==b"synthetic"

