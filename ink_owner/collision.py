"""Rehearse a normalized name collision in newly created synthetic stores only."""
from argparse import ArgumentParser
from contextlib import closing
import csv
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

import numpy as np
import tifffile
import stage_tifxyz as stage
from mesh_reuse.common import check_file, independent, require
from mesh_reuse.demo import copy_closed
from . import channel_checks as cc
from . import demo, plan
from .ink_history import W00_OWNER


def manual_omission(snapshot, earlier, work):
    """Scripted fixed skip with a full current listing and visible payload comparison."""
    db = work/"manual.vcobj"
    copy_closed(snapshot, db)
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1", uri=True)) as con:
        rows = list(con.execute(
            "SELECT uuid,kind,state,meta,version,storage_ref FROM objects"))
        require(len(rows) == 1, "manual check expected one existing surface")
        uid, kind, state, meta, version, geom = rows[0]
        require(str(UUID(bytes=uid)) == W00_OWNER and kind == "surface" and state == 0,
                "unexpected earlier owner")
        require(json.loads(meta)["coordinates"] == dict(volume_uuid=cc.VOLUME, scale_factor=1),
                "unconfirmed frame")
        rev, = con.execute("SELECT revision_uuid FROM object_heads WHERE object_uuid=?", (uid,)).fetchone()
    dest = work/"manual.tifxyz"
    subprocess.run(["vc_object_export","--db",str(db),"--uuid",W00_OWNER,"--output",str(dest)],
                   check=True, capture_output=True, timeout=300)
    info = stage.parse((dest/"meta.json").read_bytes())
    require(info["uuid"] == W00_OWNER and info["coordinates"] == dict(volume_uuid=cc.VOLUME,scale_factor=1)
            and info["scale"] == [0.05,0.05], "manual export frame differs")
    files = {"meta.json","x.tif","y.tif","z.tif","ink_reader_v3.tif"}
    require({p.name for p in dest.iterdir()} == {p.name for p in earlier.iterdir()} == files,
            "unconfirmed roster")
    for axis in "xyz":
        a,b = [tifffile.imread(d/(axis+".tif"), maxworkers=1) for d in (earlier,dest)]
        require(a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes(), "changed XYZ")
    a,b = [tifffile.imread(d/"ink_reader_v3.tif",maxworkers=1) for d in (earlier,dest)]
    require(a.dtype == b.dtype == np.uint8 and a.shape == b.shape == cc.SHAPE, "wrong map format")
    return dict(object_version=version, object_revision=str(UUID(bytes=rev)), geometry_revision=geom,
                same_samples=np.array_equal(a,b), same_histogram=np.array_equal(
                    np.bincount(a.ravel(),minlength=256), np.bincount(b.ravel(),minlength=256)))


def exercise(work, originals, staged, helper):
    plan.match.batches(originals, staged, plan.NAMESPACE, cc.VOLUME, plan.MANIFEST)
    opts = demo.earlier_input(work, originals, W00_OWNER, ["ink_reader_v3"], helper, True)
    opts.update(originals=originals, staged=staged)
    # First prove the earlier state itself eligible. The preview makes no edit.
    original = plan.run(**opts, output=work/"original")
    require(original["missing"] == len(demo.NEIGHBORS), "wrong initial selection")
    try:
        plan.run(**opts, output=work/"preview", check_name="Reader-V3")
    except ValueError as e:
        require("channel name collision with ink_reader_v3" in str(e)
                and not (work/"preview").exists(), "wrong preview refusal")
    else:
        raise ValueError("collision was not caught")

    # Deliberately bypass the warning on a different disposable copy.
    victim = work/"test-only.vcobj"
    copy_closed(opts["copy"], victim)
    demo.fixture(work/"different.tif", "ink_ink9um_s43")
    parent, source = demo.contract.ROUTES[W00_OWNER]
    observations = []
    for action, file in (("before",None), ("replaced","different.tif"), ("restored","ink_reader_v3.tif")):
        location = work/action
        location.mkdir()
        if file:
            command = [sys.executable,"-B",str(work/"segment_ink.py"),str(work/parent/source),
                       "--work",str(work/"rename"),"--prediction",str(work/file),"--name","Reader-V3",
                       "--target","store","--store",str(victim),"--store-uuid",W00_OWNER,
                       "--author","offline-control"]
            result = subprocess.run(command, capture_output=True, text=True, timeout=300, check=True)
            require("channel ink_reader_v3:" in result.stdout, "helper did not select the tested key")
        current = location/"copy.vcobj"
        signed = copy_closed(victim,current)
        record = manual_omission(current,opts["earlier"],location)
        if not file:
            baseline = record
        else:
            try:
                plan.run(**dict(opts, copy=current, snapshot_sha256=signed), output=location/"proposal")
            except ValueError:
                require(not (location/"proposal").exists(), "published after a failed history check")
            else:
                raise ValueError("replacement history was accepted")
        same_revision = all(record[k] == baseline[k] for k in ("object_revision","geometry_revision"))
        require(record["object_version"] == len(observations)+2 and record["same_histogram"]
                and record["same_samples"] == (action != "replaced") and same_revision == (file is None),
                "unexpected native replacement behavior")
        observations.append(dict(state=action, object_version=record["object_version"],
                                 same_histogram=bool(record["same_histogram"]),
                                 current_pixels_match=bool(record["same_samples"]),
                                 pinned_revisions_match=same_revision, planner_accepts=file is None))
    return observations


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("originals","staged","out"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--helper",type=Path,required=True)
    args = parser.parse_args()
    originals, staged = stage.checked_path(args.originals), stage.checked_path(args.staged)
    dest, tool = stage.checked_path(args.out,new=True), check_file(args.helper)
    independent(originals,staged,dest,tool)
    require(dest.suffix == ".csv", "use a new private CSV")
    with TemporaryDirectory(dir=dest.parent, prefix=".collision-") as t:
        records = exercise(Path(t), originals, staged, tool)
        csvfile = Path(t)/"observations.csv"
        with csvfile.open("x",encoding="utf8",newline="") as stream:
            w = csv.DictWriter(stream, fieldnames=records[0],lineterminator="\n")
            w.writeheader()
            w.writerows(records)
        os.link(csvfile,dest)
    print(dest.read_text(encoding="utf8"))


if __name__ == "__main__":
    main()

