"""Synthetic, file-only tests for the named-surface comparison."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
from uuid import UUID, uuid5

import numpy as np
import pytest
import tifffile

from mesh_reuse.surface_witness import compare_export


NS = "0b649680-a3f3-448e-89bf-268a115a7862"
OWNER = str(uuid5(UUID(NS), "patch:legacy_key"))
VOLUME = "20250821151531"


def put(path, xyz, *, native, source="legacy_key", derived=True):
    path.mkdir()
    y, x, _ = xyz.shape
    meta = dict(format="tifxyz", type="seg", scale=[.05,.025], uuid=source)
    if native:
        valid = xyz[..., 2] > 0
        meta.update(uuid=OWNER, name="exported_title", tiff_dimensions=[x, y],
                    coordinates=dict(volume_uuid=VOLUME, scale_factor=1),
                    bbox=[xyz[valid].min(axis=0).tolist(), xyz[valid].max(axis=0).tolist()])
        if derived:
            meta["uuid_derivation"] = dict(namespace=NS, name="patch:legacy_key")
    (path/"meta.json").write_text(json.dumps(meta), encoding="utf-8")
    for i, axis in enumerate("xyz"):
        tifffile.imwrite(path/(axis+".tif"), xyz[..., i], metadata=None)
    return path


def update_meta(path, **changes):
    p = path/"meta.json"
    doc = json.loads(p.read_bytes())
    doc.update(changes)
    p.write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture
def pair(tmp_path):
    y, x = np.indices((6,8), dtype=np.float32)
    p = np.stack([x+11,y+7,x+y+14], axis=2)
    p[0,0] = -1
    source = put(tmp_path/"input.tifxyz",p,native=False)
    out = put(tmp_path/"arbitrary-name",p,native=True)
    return out,source,dict(expected_uuid=OWNER,volume_uuid=VOLUME)


def marks(out):
    a = np.zeros((6,8),dtype=np.uint8)
    a[1,3],a[4,3] = 10,25
    tifffile.imwrite(out/"mark.tif",a,metadata=None)
    return a,sha256(a.tobytes()).hexdigest()


def test_explicit_export_and_float32_scale(pair):
    out,src,kw = pair
    result = compare_export(out,src,**kw)
    assert result["shape_yx"] == [6,8] and result["mark_sha256"] is None
    assert result["uuid"] == OWNER and result["uuid_derivation"]["namespace"] == NS
    assert result["name"] == "exported_title"
    with pytest.raises(ValueError):
        compare_export(out,out,**kw)


@pytest.mark.parametrize("change", ["owner","title_only","volume","extra","derivation","scale","mask","flip","hidden"])
def test_unapproved_mismatch(pair,change):
    out,src,kw = pair
    if change=="owner":
        update_meta(out,uuid=NS)
    elif change=="title_only":
        update_meta(src,uuid=NS,name="exported_title")
    elif change=="volume":
        update_meta(out,coordinates=dict(volume_uuid=VOLUME,scale_factor=2))
    elif change=="extra":
        update_meta(out,coordinate_binding={"unverified":True})
    elif change=="derivation":
        update_meta(out,uuid_derivation={"namespace":NS,"name":"patch:other"})
    elif change=="scale":
        update_meta(src,scale=[.025,.05])
    elif change=="mask":
        tifffile.imwrite(out/"mask.tif",np.ones((6,8),np.uint8))
    elif change=="flip":
        for path in out.glob("*.tif"):
            tifffile.imwrite(path,tifffile.imread(path,maxworkers=1)[:,::-1])
    else:
        p=src/"x.tif"
        a=tifffile.imread(p,maxworkers=1)
        a[3,2]=np.nextafter(a[3,2],np.float32(np.inf))
        tifffile.imwrite(p,a)
    with pytest.raises(ValueError):
        compare_export(out,src,**kw)


def test_prior_export_must_be_distinct_and_match_every_sample(pair,tmp_path):
    out,src,kw = pair
    a,digest=marks(out)
    first=shutil.copytree(out,tmp_path/"prior")
    with pytest.raises(ValueError):
        compare_export(out,src,**kw)
    with pytest.raises(ValueError):
        compare_export(out,src,synthetic_witness=out,mark_sha256=digest,**kw)
    kw.update(synthetic_witness=first,mark_sha256=digest)
    assert compare_export(out,src,**kw)["mark_nonzero"]==2
    a[1,3],a[4,3]=a[4,3],a[1,3]
    tifffile.imwrite(first/"mark.tif",a)
    with pytest.raises(ValueError):
        compare_export(out,src,**kw)


def test_prior_staged_mark_requires_canonical_owner_and_independent_digest(pair,tmp_path):
    out,src,kw=pair
    a,digest=marks(src)
    meta=json.loads((out/"meta.json").read_bytes())
    del meta["uuid_derivation"]
    (out/"meta.json").write_text(json.dumps(meta), encoding="utf-8")
    tifffile.imwrite(out/"mark.tif",a,compression="deflate")
    kw.update(synthetic_witness=src/"mark.tif",mark_sha256=digest)
    with pytest.raises(ValueError):
        compare_export(out,src,**kw)
    update_meta(src,uuid=OWNER)
    assert compare_export(out,src,**kw)["mark_sha256"]==digest
    bad = tmp_path/"mark.tif"
    shutil.copyfile(src/"mark.tif",bad)
    for overrides in (dict(synthetic_witness=bad), dict(mark_sha256="0"*64),
                      dict(mark_sha256=None), dict(synthetic_witness=None)):
        with pytest.raises(ValueError):
            compare_export(out,src,**{**kw,**overrides})
    tifffile.imwrite(out/"mark.tif",a.astype("u2"))
    with pytest.raises(ValueError):
        compare_export(out,src,**kw)


def test_sub_float32_scale_drift_must_not_pass(pair):
    out, src, options = pair
    assert np.float32(.05) == np.float32(.050000001)
    update_meta(src, scale=[.050000001, .025])
    with pytest.raises(ValueError, match="scale"):
        compare_export(out, src, **options)


def test_display_title_does_not_recover_a_renamed_source(pair):
    out, src, options = pair
    update_meta(src, name="exported_title")
    assert src.stem != "exported_title"
    with pytest.raises(ValueError, match="literal folder"):
        compare_export(out, src, **options)
