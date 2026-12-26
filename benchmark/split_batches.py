"""Offline two-batch check of the PHerc. 139 staging CLI.

    python benchmark/split_batches.py ORIGINALS FULL_STAGE OUT.csv

The pinned originals have no mark.tif files. This diagnostic adds synthetic
uint8 sidecars to disposable copies. It verifies file preservation and stable
identity, without running Villa or inspecting any store. All extra TIFFs and
the deliberately rotated duplicate stay in a temporary directory.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import tifffile


NS = "92f90373-5de6-48f0-860d-a5b35027df1a"
REFERENCE = "eaef6f75abfa10d277747c582677abedfa3765e1e3ffbb0171fca722ee17670d"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def invoke(tool, source, dest=None, *, priors=(), verify=False, reject=False):
    args = [sys.executable, "-B", str(tool), str(source)]
    if dest is not None:
        args.append(str(dest))
    args.extend(["--namespace", NS])
    for prior in priors:
        args.extend(["--prior", str(prior)])
    if dest is None:
        args.append("--check")
    if verify:
        args.append("--verify")
    proc = subprocess.run(args, capture_output=True, text=True)
    if reject:
        if proc.returncode != 1 or "repeats a prior batch" not in proc.stderr or dest.exists():
            raise ValueError(f"Expected prior collision refusal, got {proc.stderr!r}")
    elif proc.returncode:
        raise ValueError(f"Staging command failed: {proc.stderr}")


def annotated_copies(originals, reference, tmp):
    names = sorted(reference)
    sidecars = {}
    for i, name in enumerate(names):
        target = tmp / ("A" if i < len(names)//2 else "B") / name
        shutil.copytree(originals/name, target)
        # Distinct rasters make a sidecar swap observable. They do not label
        # papyrus or imply any meaning for a specific source coordinate.
        y, x = np.indices(reference[name]["shape_yx"])
        mark = ((x + 3*y + i) % 4 + 1).astype("uint8")
        tifffile.imwrite(target/"mark.tif", mark, metadata=None)
        sidecars[name] = digest(target/"mark.tif")
    if len(set(sidecars.values())) != len(names):
        raise ValueError("Expected distinct test files")
    return sidecars


def rotation_control(tool, raw, prior, tmp):
    """Same XYZ samples in a 90-degree rotation with a fresh folder name."""
    scratch = tmp/"challenge"
    altered = scratch/"rotated-control.tifxyz"
    altered.mkdir(parents=True)
    shutil.copyfile(raw/"meta.json", altered/"meta.json")
    for axis in "xyz":
        filename = axis+".tif"
        image = tifffile.imread(raw/filename, maxworkers=1)
        tifffile.imwrite(altered/filename, np.rot90(image), metadata=None)
    # A successful standalone preflight isolates the cross-batch check.
    invoke(tool, scratch)
    invoke(tool, scratch, tmp/"rejected", priors=[prior], reject=True)


def trial(tool, tmp, order, reference, sidecars):
    run = tmp / order
    run.mkdir()
    priors, combined = [], {}
    for label in order:
        source = tmp/label
        out = run/label
        invoke(tool, source, priors=priors)
        invoke(tool, source, out, priors=priors)
        invoke(tool, source, out, priors=priors, verify=True)
        manifest = out/"staging.json"
        batch = json.loads(manifest.read_bytes())
        if batch["namespace"] != NS or batch["schema_version"] != 1:
            raise ValueError("Unexpected manifest context")
        for row in batch["surfaces"]:
            name = row["folder"]
            if name in combined or name not in reference:
                raise ValueError("Repeated or unexpected surface")
            mark = row["files"].pop("mark.tif")
            if not (mark == sidecars[name] == digest(source/name/"mark.tif") == digest(out/name/"mark.tif")):
                raise ValueError("Synthetic mark changed")
            if row != reference[name]:
                raise ValueError("Surface identity or original file inventory changed")
            combined[name] = row
        priors.append(manifest)
    merged = dict(namespace=NS, schema_version=1, surfaces=[combined[k] for k in sorted(combined)])
    raw = (json.dumps(merged, indent=2, sort_keys=True, ensure_ascii=False)+"\n").encode()
    checksum = hashlib.sha256(raw).hexdigest()
    if checksum != REFERENCE or len({r["uuid"] for r in combined.values()}) != 37:
        raise ValueError("Reassembled record differs from the pinned full batch")
    rotation_control(tool, sorted((tmp/order[0]).iterdir())[0], priors[0], run)
    return dict(order=order, first=len(list((tmp/order[0]).iterdir())),
                second=len(list((tmp/order[1]).iterdir())), matching_uuids=len(combined),
                synthetic_marks_verified=len(combined), rotated_copy_rejected=1,
                reassembled_sha256=checksum)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("originals", "full_stage", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1],
                   help="trusted local staging source checkout")
    a = p.parse_args()
    if a.out.suffix != ".csv" or a.out.exists() or any(
            a.out.resolve().is_relative_to(d.resolve()) for d in (a.originals, a.full_stage)):
        p.error("choose a new CSV outside the inputs")
    tool = a.checkout/"stage_tifxyz.py"
    verifier = a.checkout/"source"/"fetch_meshes139.py"
    command = [sys.executable, "-B", str(verifier), str(a.originals), "--verify-only"]
    subprocess.run(command, check=True)
    path = a.full_stage/"staging.json"
    if digest(path) != REFERENCE:
        raise ValueError("Expected the full-batch manifest specified in NATIVE.md")
    invoke(tool, a.originals, a.full_stage, verify=True)
    reference = {r["folder"]: r for r in json.loads(path.read_bytes())["surfaces"]}
    with tempfile.TemporaryDirectory(dir=a.out.parent) as scratch:
        tmp = Path(scratch)
        sidecars = annotated_copies(a.originals, reference, tmp)
        rows = [trial(tool, tmp, order, reference, sidecars) for order in ("AB", "BA")]
    subprocess.run(command, check=True)
    if digest(path) != REFERENCE:
        raise ValueError("Full-batch manifest changed")
    with a.out.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
