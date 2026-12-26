"""Native comparison on synthetic prior IDs and a pinned, unmarked real batch.

No database argument. All trial imports, including deliberately bad controls,
use new isolated stores under the private Linux output parent.
"""
from argparse import ArgumentParser
from contextlib import closing
import csv
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

import numpy as np
import tifffile
import stage_tifxyz as stage
from . import capture, plan
from .common import independent, require, write_new
from .match import batches


def copy_closed(src, dest):
    for suffix in ("-wal", "-shm", "-journal"):
        require(not os.path.lexists(str(src)+suffix), "unexpected sidecar after CLI exit")
    digest = stage.file_hash(src)
    with src.open("rb") as source, dest.open("xb") as out:
        shutil.copyfileobj(source, out, 1024*1024)
    require(digest == stage.file_hash(dest) == stage.file_hash(src), "scratch snapshot changed")
    return digest


def ingest(db, files, ns, volume):
    command = ["vc_object_ingest", "--db", str(db), "--author", "rehearsal", "--no-progress",
               "--derive-uuids", ns]
    if volume:
        command.extend(["--volume-uuid", volume, "--scale-factor", "1"])
    for entry in files:
        command.extend(["--surface", str(entry)])
    p = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=600)
    require(p.returncode == 0, "unexpected native ingest failure "+p.stderr[-320:])


def prepare(old, originals, keys, ns, policy, with_mark):
    """Create isolated training inputs. No external helper code or marks are loaded."""
    old.mkdir()
    owners, options = {}, {}
    for i, name in enumerate(keys):
        src, dst = originals/name, old/name
        dst.mkdir()
        for k in "xyz":
            shutil.copyfile(src/(k+".tif"), dst/(k+".tif"))
        meta = stage.parse((src/"meta.json").read_bytes())
        require(meta["uuid"] == stage.PLACEHOLDER, "rehearsal requires original placeholders")
        if policy == "segment-ink":
            # ID and origin rule of Kwon's write_store_folder at a82f795.
            options["segment_parent"] = "mesh"
            meta["segment_ink_source_uuid"] = meta["uuid"]
            meta["uuid"] = str(uuid5(UUID("6f0c1d52-3b1e-5e7a-9f43-5e9a1c0b7d21"),
                                     "mesh/"+name+"/"+meta["uuid"]))
        else:
            meta["uuid"] = str(uuid5(UUID(ns), "training-owner:"+name))
        owners[name] = meta["uuid"]
        write_new(dst/"meta.json", (json.dumps(meta, indent=2)+"\n").encode())
        if with_mark and i == 0:
            active = tifffile.imread(src/"z.tif", maxworkers=1) > 0
            marks = np.zeros_like(active, dtype=np.uint8)
            marks.ravel()[np.flatnonzero(active.ravel())[::1000]] = 17
            with (dst/"mark.tif").open("xb") as f:
                tifffile.imwrite(f, marks, metadata=None, photometric="minisblack")
            options.update(mark_owner=meta["uuid"], mark_sha256=stage.sha(marks.tobytes()))
    return owners, options


def controls(db, expected, signatures, identities):
    """Independently count stored v1 identities and validate every point-tile index."""
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1", uri=True)) as con:
        require(con.execute("PRAGMA quick_check").fetchall() == [("ok",)], "store check failed")
        objects = list(con.execute("SELECT uuid,geometry_manifest,meta FROM objects WHERE kind='surface'"))
        ordered = {}
        for key, raw, metadata in objects:
            uid = str(UUID(bytes=key))
            require(stage.parse(metadata.encode("utf8"))["coordinates"] == expected, "frame not recorded")
            desc = stage.parse(raw.encode('utf8'))["arrays"]["points"]
            h,w,d = desc["shape"]
            require(d == 3 and desc["dtype"] == "<f4" and min(h,w)>0 and h*w<=2000000, "wrong grid")
            points = np.empty((h,w,3), dtype="<f4")
            tiles = iter(desc["chunks"])
            for y in range(0,h,128):
                for x in range(0,w,128):
                    digest = next(tiles)
                    payload, = con.execute("SELECT data FROM geometry_chunks WHERE hash=?",
                                           (bytes.fromhex(digest),)).fetchone()
                    require(stage.sha(payload) == digest, "wrong control tile")
                    part = points[y:y+128,x:x+128]
                    part[:] = np.frombuffer(payload, "<f4").reshape(part.shape)
            require(next(tiles, None) is None, "extra control tiles")
            ordered[uid] = stage.sha(points.tobytes())
        expected_ids = {uid:signatures[name]["ordered_xyz_sha256"] for uid,name in identities.items()}
        require(ordered == expected_ids and len(ordered) == len(objects), "unexpected control payloads")
        return len(ordered), len(set(ordered.values()))


def exercise(work, originals, staged, ns, volume, manifest, indices, policy, with_mark):
    target = batches(originals, staged, ns, volume, manifest)
    rows = target["rows"]
    names = sorted(rows)
    require(indices and sorted(set(indices)) == indices and min(indices)>=0 and max(indices)<len(names),
            "use unique ascending zero-based indices from the stage")
    old_keys = [names[i] for i in indices]
    new_keys = sorted(set(names)-set(old_keys))
    previous, prior = work/"earlier", work/"prior"
    owners, flags = prepare(previous, originals, old_keys, ns, policy, with_mark)
    doc, changes = stage.plan(previous, stage.checked_uuid(ns), ())
    stage.check_prior([], doc)
    stage.stage(previous, prior, doc, changes)
    current_ids = {r["uuid"]:n for n,r in rows.items()}
    old_ids = {uid:n for n,uid in owners.items()}
    require(not set(old_ids) & set(current_ids), "the control needs distinct old IDs")
    expected = dict(volume_uuid=volume, scale_factor=1)
    start, bare = work/"first.vcobj", work/"before.vcobj"
    # Reverse the chosen input order. A prefix or first-survivor guess is insufficient.
    ingest(start, [prior/n for n in reversed(old_keys)], ns, volume)
    snap = copy_closed(start, bare)
    bundle = work/"before"
    opts = {k:v for k,v in flags.items() if k in {"mark_owner", "mark_sha256"}}
    receipt = capture.capture(bare, bundle, snapshot_sha256=snap, **opts)
    config = dict(originals=originals, staged=staged, bundle=bundle, output=work/"proposal",
                  namespace=ns, volume=volume, manifest_sha256=manifest, receipt_sha256=receipt,
                  snapshot_sha256=snap, prior=prior, prior_sha256=stage.file_hash(prior/"staging.json"),
                  **flags)
    first = plan.run(**config)
    config["plan_sha256"] = first["plan_sha256"]
    require(plan.run(**config) == first, "preflight could not be repeated")
    report = stage.parse((config["output"]/"plan.json").read_bytes())
    require([row["folder"] for row in report["additions"]] == new_keys
            and {r["folder"]:r["owner"] for r in report["retained"]} == owners,
            "different from the independently known omission set")
    # A separate disposable control removes the inherited ID on copies only.
    keyless = work/"keyless"
    keyless.mkdir()
    for name in names:
        (keyless/name).mkdir()
        for axis in "xyz":
            shutil.copyfile(originals/name/(axis+".tif"), keyless/name/(axis+".tif"))
        raw = stage.parse((originals/name/"meta.json").read_bytes())
        require(raw.pop("uuid") == stage.PLACEHOLDER, "expected an original placeholder")
        write_new(keyless/name/"meta.json", stage.manifest_bytes(raw))
    for label in ("full", "keyless", "manual", "planned"):
        scratch = work/(label+".vcobj")
        require(copy_closed(bare, scratch) == snap, "wrong initial state")
        if label == "full":
            ingest(scratch, [staged], ns, volume)
        elif label == "keyless":
            ingest(scratch, [keyless], ns, volume)
        elif new_keys:
            files = [staged/n for n in new_keys] if label == "manual" else [config["output"]/"missing"]
            ingest(scratch, files, ns, volume)
        trial = work/(label+"-closed.vcobj")
        digest = copy_closed(scratch, trial)
        added = current_ids if label in ("full", "keyless") else {rows[n]["uuid"]:n for n in new_keys}
        counts = controls(trial, expected, target["signatures"], {**old_ids, **added})
        if label == "full":
            full = counts
        elif label == "keyless":
            fallback = counts
        elif label == "manual":
            manual = counts
        else:
            planned = counts
            after = work/"after"
            after_sha = capture.capture(trial, after, snapshot_sha256=digest, **opts)
            verdict = plan.run(**config, after=after, after_sha256=after_sha, after_snapshot_sha256=digest)
            require(verdict["verified_surfaces"] == len(rows) and verdict["remaining"] == 0,
                    "different final roster")
    require(planned == manual == (len(rows), len(rows)) and full == fallback == (len(rows)+len(owners),len(rows)),
            "unexpected comparison")
    require(stage.file_hash(bare) == snap, "initial witness changed")
    return dict(volume=volume, previous_keys=policy, requested=len(names), retained=first["retained"],
                marked_samples=sum(r["mark_nonzero"] for r in report["retained"]),
                full_owners=full[0], full_distinct=full[1], keyless_owners=fallback[0],
                keyless_distinct=fallback[1], manual_owners=manual[0],
                added=first["missing"], final_owners=planned[0], final_distinct=planned[1],
                old_revisions_preserved=True, remaining=verdict["remaining"])


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("originals", "staged", "out"):
        p.add_argument(key, type=Path)
    for key in ("namespace", "volume", "manifest-sha256", "keep"):
        p.add_argument("--"+key, required=True)
    p.add_argument("--policy", choices=("segment-ink", "custom"), required=True)
    p.add_argument("--with-mark", action="store_true", help="add a synthetic mark to one earlier input")
    a = p.parse_args()
    out = stage.checked_path(a.out, new=True)
    originals, staged = stage.checked_path(a.originals), stage.checked_path(a.staged)
    independent(originals, staged, out)
    require(out.suffix == ".csv", "use a new CSV name")
    with TemporaryDirectory(dir=out.parent, prefix=".reuse-replay-") as tmp:
        result = exercise(Path(tmp), originals, staged, a.namespace, a.volume, a.manifest_sha256,
                          [int(i) for i in a.keep.split(",")], a.policy, a.with_mark)
        receipt = Path(tmp)/"summary.csv"
        with receipt.open("x", encoding="utf8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=result, lineterminator="\n")
            w.writeheader()
            w.writerow(result)
        os.link(receipt, out)
    print(out.read_text(encoding="utf8"))


if __name__ == "__main__":
    main()

