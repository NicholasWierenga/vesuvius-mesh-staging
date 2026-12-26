"""Rehearse preservation of a full-canvas channel owner using only synthetic grayscale.

This creates its own disposable stores. It accepts no database or map inputs.
It runs a trusted, pinned local copy of Kwon's helper in prediction-input mode.
"""
from argparse import ArgumentParser
from contextlib import closing
import csv
import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

import numpy as np
import tifffile
import stage_tifxyz as stage
from mesh_reuse.common import check_file, independent, require, write_new
from mesh_reuse.demo import controls, copy_closed, ingest
from . import channel_checks as cc
from . import contract, plan
from .ink_history import OWNER, W00_OWNER

HELPER = "b7bb19d46f72f96f5e2d96e899004bedcf093cb09bb2e5062879792b0f619f16"
CHANNELS = {
    "ink_ink9um_s43": "1b45717f96605657c40cab173c4b2f5c0b5a09f0eb59a67608f75af472d12b78",
    "ink_reader_v3": "8d1a53b06020d0ee102cc672eef5d4b84eadd39a1706044c1dfecfc5dbf2603d",
}
# Independent manual omission control, selected before invoking the planner.
NEIGHBORS = ("20260220214732-on-20250821151531-9.366um.tifxyz",
             "20260221022814-on-20250821151531-9.366um.tifxyz")


def fixture(path, name):
    """Two non-reading patterns with identical histograms and different pixel order."""
    x = np.arange(4760, dtype=np.uint32)[None, :]
    a = np.empty((4220,4760), dtype=np.uint8)
    for r in range(0,len(a),128):
        y = np.arange(r,min(r+128,len(a)),dtype=np.uint32)[:,None]
        a[r:r+128] = ((x*13+y*23+(x//113)*11+(y//151)*19+x*y%251)%256).astype(np.uint8)
    if name == "ink_reader_v3":
        a = a[:,::-1].copy()
    require(stage.sha(a.tobytes()) == CHANNELS[name], "unexpected synthetic channel")
    with path.open("xb") as out:
        tifffile.imwrite(out, a, metadata=None, photometric="minisblack")


def earlier_input(work, originals, owner, names, helper, additive):
    tool = work/"segment_ink.py"
    code = check_file(helper).read_bytes().replace(b"\r\n", b"\n")
    require(stage.sha(code) == HELPER, "unexpected segment_ink.py revision")
    write_new(tool, code)
    parent, leaf = contract.ROUTES[owner]
    source = work/parent/leaf
    shutil.copytree(originals/cc.SOURCE,source)
    root = work/"helper"
    earlier = root/(leaf+"-store")
    require(not root.exists(), "use an empty helper work directory")

    def invoke(name, target, *extra):
        command = [sys.executable,"-B",str(tool),str(source),"--work",str(root),"--target",target,
                   "--prediction",str(work/(name+".tif")),"--name",name,*extra]
        subprocess.run(command, check=True, capture_output=True, timeout=300)

    for name in names:
        fixture(work/(name+".tif"), name)
        invoke(name, "store-folder")
        require(stage.file_hash(work/(name+".tif")) == stage.file_hash(earlier/(name+".tif")),
                "helper changed channel file bytes")
    # Independent declarations come from the synthetic generator, not the export.
    receipt = contract.create(earlier, owner, [k+"="+CHANNELS[k] for k in names])
    path = work/"source.json"
    write_new(path, stage.manifest_bytes(receipt))
    store = work/"first.vcobj"
    opts = {}
    if additive:
        # Also make a matching, initially bare input at the same literal key.
        bare_folder = work/"empty"/earlier.name
        write = runpy.run_path(str(tool))["write_store_folder"]
        require(write(source, stage.parse((source/"meta.json").read_bytes()), bare_folder, {}) == owner,
                "helper owner changed")
        ingest(store,[bare_folder],plan.NAMESPACE,cc.VOLUME)
        bare = work/"bare.vcobj"
        opts.update(bare=bare, bare_sha256=copy_closed(store,bare))
        for name in names:
            invoke(name,"store","--store",str(store),"--store-uuid",owner,"--author","offline-841")
    else:
        ingest(store,[earlier],plan.NAMESPACE,cc.VOLUME)
    before = work/"before.vcobj"
    return dict(copy=before, snapshot_sha256=copy_closed(store,before), earlier=earlier, receipt=path,
                receipt_sha256=stage.file_hash(path), **opts)


def owner_state(file, uid):
    """Compare the earlier owner's actual history, including on the bad retry."""
    with closing(sqlite3.connect(file.as_uri()+"?mode=ro&immutable=1", uri=True)) as con:
        con.execute("PRAGMA trusted_schema=OFF")
        version, ref, manifest = con.execute(
            "SELECT version,storage_ref,geometry_manifest FROM objects WHERE uuid=?",
            (UUID(uid).bytes,)).fetchone()
    history = plan.history_sha(file, dict(uuid=uid, id=1, reference={"version":version}))
    channels = sorted(set(json.loads(manifest)["arrays"])-{"points"})
    return version, ref, history, channels


def exercise(work, originals, staged, helper, route, profile, count):
    target = plan.match.batches(originals, staged, plan.NAMESPACE, cc.VOLUME, plan.MANIFEST)
    owner = OWNER if route == "catalog" else W00_OWNER
    names = list(CHANNELS)[-count:]
    opts = earlier_input(work, originals, owner, names, helper, profile=="additive")
    opts.update(originals=originals, staged=staged, output=work/"proposal")
    first = plan.run(**opts)
    proposed = stage.parse((opts["output"]/"plan.json").read_bytes())
    require(tuple(r["folder"] for r in proposed["additions"]) == NEIGHBORS,
            "selection differs from manual control")
    initial = owner_state(opts["copy"],owner)
    require(initial[3] == sorted(names), "different initial channel names")
    ordinary = {row["uuid"]:name for name,row in target["rows"].items()}
    alias = target["rows"][cc.SOURCE]["uuid"]
    bare_ids = {uid:n for uid,n in ordinary.items() if uid != alias}
    counts = {}
    for arm in ("full","manual","planned"):
        copy = work/(arm+".vcobj")
        require(copy_closed(opts["copy"],copy) == opts["snapshot_sha256"], "different starting clone")
        files = {"full":[staged], "manual":[staged/n for n in NEIGHBORS],
                 "planned":[opts["output"]/"missing"]}[arm]
        if arm == "planned":
            require(stage.file_hash(copy) == opts["snapshot_sha256"], "wrong verified clone")
            require(plan.run(**dict(opts, copy=copy), plan_sha256=first["plan_sha256"]) == first,
                    "prepared files or intended clone no longer match")
        ingest(copy, files, plan.NAMESPACE, cc.VOLUME)
        after = work/(arm+"-closed.vcobj")
        digest = copy_closed(copy, after)
        ids = dict(ordinary if arm == "full" else bare_ids)
        ids[owner] = cc.SOURCE
        counts[arm] = controls(after, {"volume_uuid":cc.VOLUME, "scale_factor":1}, target["signatures"], ids)
        require(owner_state(after,owner) == initial, "earlier owner's history changed")
        if arm == "full":
            with closing(sqlite3.connect(after.as_uri()+"?mode=ro&immutable=1",uri=True)) as con:
                manifest, = con.execute("SELECT geometry_manifest FROM objects WHERE uuid=?",
                                        (UUID(alias).bytes,)).fetchone()
            require(set(json.loads(manifest)["arrays"]) == {"points"}, "duplicate had earlier channels")
        else:
            verified = plan.run(**opts, plan_sha256=first["plan_sha256"], after=after, after_sha256=digest)
            require(verified["remaining"] == 0 and verified["same_revision"]
                    and verified["preserved_bytes"] == count*20_087_200, "incomplete selective result")
    require(counts["full"] == (4,3) and counts["manual"] == counts["planned"] == (3,3),
            "unexpected grid counts")
    return dict(route=route, profile=profile, owner=owner, object_version=initial[0], maps=count,
                full_owners=counts["full"][0], full_distinct=counts["full"][1], duplicate_maps=0,
                manual_owners=counts["manual"][0], added=first["missing"], planned_owners=counts["planned"][0],
                planned_distinct=counts["planned"][1], retained_bytes=verified["preserved_bytes"],
                same_object_revision=True, same_geometry_revision=True, remaining=0)


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("originals","staged","out"):
        p.add_argument(name,type=Path)
    p.add_argument("--helper",type=Path,required=True)
    p.add_argument("--route",choices=("catalog","roundtrip"),required=True)
    p.add_argument("--profile",choices=("initial","additive"),required=True)
    p.add_argument("--count",type=int,choices=(1,2),required=True)
    a = p.parse_args()
    originals, staged = stage.checked_path(a.originals), stage.checked_path(a.staged)
    dest, tool = stage.checked_path(a.out,new=True), check_file(a.helper)
    independent(originals, staged, dest, tool)
    require(dest.suffix == ".csv", "write a new CSV outside the inputs")
    with TemporaryDirectory(dir=dest.parent,prefix=".w00-demo-") as t:
        result = exercise(Path(t), originals, staged, tool, a.route, a.profile, a.count)
        receipt = Path(t)/"summary.csv"
        with receipt.open("x",newline="",encoding="utf8") as f:
            w = csv.DictWriter(f,fieldnames=result,lineterminator="\n")
            w.writeheader()
            w.writerow(result)
        os.link(receipt,dest)
    print(dest.read_text(encoding="utf8"))


if __name__ == "__main__":
    main()

