"""Folder-level simulation, including external owner provenance. No native executable."""
from pathlib import Path
import shutil
from uuid import UUID, uuid5

import numpy as np
import pytest
import tifffile

import stage_tifxyz as stage
from mesh_reuse import match, plan
from mesh_reuse.common import hashes


NS = UUID("80379217-bb00-404d-a9c9-86baf0d41609")
VOL = "20251230095414"
PARENT = "mesh"
LABELS = ["a-on-"+VOL+".tifxyz", "b-on-"+VOL+".tifxyz"]


def stage_folders(root, dest):
    doc, edits = stage.plan(root, NS, ())
    stage.stage(root, dest, doc, edits)
    return stage.file_hash(dest/"staging.json")


@pytest.fixture
def example(tmp_path):
    raw, new, old, prior, bundle, output = [tmp_path/n for n in ("raw","stage","old","prior","bundle","out")]
    for index, name in enumerate(LABELS):
        folder = raw/name
        folder.mkdir(parents=True)
        y,x = np.indices((4,5), dtype=np.float32)
        for axis, a in zip("xyz", (x+index*6, y, x+y+1)):
            tifffile.imwrite(folder/(axis+".tif"), a, metadata=None)
        meta = dict(type="seg", format="tifxyz", scale=[0.125,0.125], uuid=stage.PLACEHOLDER)
        (folder/"meta.json").write_bytes(stage.manifest_bytes(meta))
    fresh_sha = stage_folders(raw,new)
    first = LABELS[0]
    uid = str(uuid5(UUID("6f0c1d52-3b1e-5e7a-9f43-5e9a1c0b7d21"), "mesh/"+first+"/output_tifxyz"))
    shutil.copytree(raw/first,old/first)
    prev = dict(meta, uuid=uid, segment_ink_source_uuid=stage.PLACEHOLDER)
    (old/first/"meta.json").write_bytes(stage.manifest_bytes(prev))
    mark = np.zeros((4,5), dtype=np.uint8)
    mark[2,1] = 4
    tifffile.imwrite(old/first/"mark.tif", mark, metadata=None)
    mark_sha = stage.sha(mark.tobytes())
    prior_sha = stage_folders(old,prior)
    target = match.batches(raw,new,str(NS),VOL,fresh_sha)
    exported = bundle/(uid+".tifxyz")
    shutil.copytree(old/first,exported)
    coord = dict(volume_uuid=VOL, scale_factor=1)
    display = Path(first).stem
    exported_meta = dict(prev, coordinates=coord, name=display, tiff_dimensions=[5,4],
                         bbox=[[0,0,1],[4,3,8]])
    (exported/"meta.json").write_bytes(stage.manifest_bytes(exported_meta))
    pos = dict(store=str(uuid5(NS,"store")), generation=str(uuid5(NS,"generation")), commit_sequence=1)
    ref = dict(store=pos["store"], generation=pos["generation"], object=uid, version=1)
    obj = dict(id=1, uuid=uid, name=display, coordinates=coord, reference=ref, channels=["mark"],
               source={"segment_ink_source_uuid":stage.PLACEHOLDER}, signature=target["signatures"][first],
               mark_sha256=mark_sha, export_files=hashes(exported), object_revision=str(uuid5(NS,"object")),
               geometry_revision=str(uuid5(NS,"geometry")))
    snap = "c"*64
    receipt = dict(format="surface-v1-villa-54e1f07", snapshot_sha256=snap, position=pos, objects=[obj])
    (bundle/"capture.json").write_bytes(stage.manifest_bytes(receipt))
    return dict(originals=raw, staged=new, bundle=bundle, output=output, namespace=str(NS), volume=VOL,
                manifest_sha256=fresh_sha, receipt_sha256=stage.file_hash(bundle/"capture.json"),
                snapshot_sha256=snap, prior=prior, prior_sha256=prior_sha, segment_parent=PARENT,
                mark_owner=uid, mark_sha256=mark_sha)


def test_existing_alias_and_mark_are_never_reissued(example):
    result = plan.run(**example)
    assert (result["retained"], result["missing"]) == (1, 1)
    out = example["output"]
    assert [p.name for p in (out/"missing").iterdir()] == LABELS[1:]
    assert not list(out.rglob("mark.tif"))
    report = stage.parse((out/"plan.json").read_bytes())
    keep, = report["retained"]
    assert keep["owner"] == example["mark_owner"] != keep["proposed_uuid"]
    assert keep["mark_nonzero"] == 1
    assert plan.run(**example, plan_sha256=result["plan_sha256"]) == result
    with pytest.raises(FileExistsError):
        plan.run(**example)
    (out/"missing"/LABELS[1]/"x.tif").write_bytes(b"changed")
    with pytest.raises(ValueError, match="prepared file"):
        plan.run(**example, plan_sha256=result["plan_sha256"])


@pytest.mark.parametrize(("key","value"), [
    ("volume","20260219122222"), ("namespace",str(uuid5(NS,"other"))),
    ("prior_sha256","0"*64), ("receipt_sha256","0"*64), ("manifest_sha256","0"*64),
    ("snapshot_sha256","0"*64), ("segment_parent","elsewhere"), ("segment_parent",None),
    ("mark_owner",None), ("mark_owner",str(uuid5(NS,"unknown"))), ("mark_sha256","f"*64),
    ("after_sha256","0"*64),
])
def test_incompatible_evidence_never_emits_a_folder(example,key,value):
    example[key] = value
    with pytest.raises(ValueError):
        plan.run(**example)
    assert not example["output"].exists()


def test_identical_metadata_with_changed_geometry_is_not_an_identity(example, tmp_path):
    # Keep metadata, point multiset, frame and folder IDs. Reverse both grid axes.
    name = LABELS[0]
    for axis in "xyz":
        path = example["originals"]/name/(axis+".tif")
        grid = tifffile.imread(path)
        tifffile.imwrite(path, grid[::-1,::-1], metadata=None)
    example["staged"] = tmp_path/"reversed"
    example["manifest_sha256"] = stage_folders(example["originals"], example["staged"])
    with pytest.raises(ValueError, match="mesh bytes|orientation"):
        plan.run(**example)
    assert not example["output"].exists()



@pytest.mark.parametrize("suffix", [
    "-ON-20260319124803", "-On-20260319124803-on-"+VOL,
    "-\uff2f\uff2e-20260319124803", "-on-20260319124803x",
])
def test_conflicting_frame_marker_with_explicit_coordinates(example, tmp_path, suffix):
    directory = tmp_path/("renamed"+suffix+".tifxyz")
    shutil.copytree(example["staged"]/LABELS[0], directory)
    path = directory/"meta.json"
    meta = stage.parse(path.read_bytes())
    meta["coordinates"] = {"volume_uuid":VOL, "scale_factor":1}
    path.write_bytes(stage.manifest_bytes(meta))
    with pytest.raises(ValueError):
        match._source(directory, meta["uuid"], VOL)
