"""Run the synthetic PHerc. 139 mark control. There is no database argument.

All edits and all exports use disposable copies in a new private directory.
The first surface import must fail with the pinned 1-of-37 result.
"""
from argparse import ArgumentParser, Namespace
import csv
import os
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
import tifffile

from benchmark.native_staging import ingest, populate_pairs, tool
from recovery139.demo import snapshot
from recovery139.inventory import checked_path, filesystem_sha256
import stage_tifxyz as stage
from . import plan
from .guard import FOLDER, MARK, NAMESPACE, SHAPE, approved, require


ROOT = Path(__file__).resolve().parents[1]


def make_fixture(originals, target):
    """Place values 1..41 at deterministic valid row-major vertices."""
    xyz = np.stack([tifffile.imread(originals/FOLDER/(axis+".tif"), maxworkers=1)
                    for axis in "xyz"], axis=-1)
    valid = (xyz >= 0).all(-1) & np.isfinite(xyz).all(-1)
    require(list(valid.shape) == SHAPE and valid.sum() >= 41, "wrong mark grid")
    y, x = np.where(valid)
    ix = np.linspace(0, len(y)-1, 41, dtype=int)
    mark = np.zeros_like(valid, dtype=np.uint8)
    mark[y[ix], x[ix]] = np.arange(1, 42, dtype=np.uint8)
    require(sha256(mark.tobytes()).hexdigest() == MARK, "wrong synthetic mark")
    with target.open("xb") as stream:
        tifffile.imwrite(stream, mark, metadata=None, photometric="minisblack")


def exercise(originals, pairs, private, *, owner, channel, mark_sha256):
    approved(owner, mark_sha256)
    require(channel == "mark" and not any(private.iterdir()),
            "expected the explicit mark channel and a fresh private directory")
    subprocess.run([sys.executable, "-B", str(ROOT/"source/fetch_meshes139.py"),
                    str(originals), "--verify-only"], check=True)
    staged = private/"staged"
    subprocess.run([sys.executable, "-B", str(ROOT/"stage_tifxyz.py"), str(originals),
                    str(staged), "--namespace", NAMESPACE], check=True)
    partial, edited, recovered = (private/(n+".vcobj") for n in ("partial", "edited", "recovered"))
    bare, marked, after = (private/(n+".vcobj") for n in ("bare", "marked", "after"))
    fixture = private/"synthetic.tif"
    make_fixture(originals, fixture)
    populate_pairs(partial, pairs, private)
    ordered = sorted(originals.glob("*.tifxyz"))
    require(len(ordered) == 37 and ordered[0].name == FOLDER, "wrong original mesh set")
    flags = [arg for folder in ordered for arg in ("--surface", str(folder))]
    ingest(partial, flags, expect_collision=True)
    subprocess.run([tool("vc_object_links"), "--db", str(partial), "--author", "offline-replay",
                    "--link-pcl-surfaces"], check=True)
    snapshot(partial, bare)
    # The mark models an earlier edit. It is never part of the recovery operation.
    snapshot(bare, edited)
    subprocess.run([tool("vc_object_ingest"), "--db", str(edited), "--author", "mark-control",
                    "--no-progress", "--surface-channel", owner, channel, str(fixture)], check=True)
    snapshot(edited, marked)
    args = Namespace(stage=staged, bare=bare, marked=marked, fixture=fixture, output=private/"proposal",
                     owner=owner, channel=channel, mark_sha256=mark_sha256,
                     bare_sha256=filesystem_sha256(bare), marked_sha256=filesystem_sha256(marked),
                     after=None, after_sha256=None, plan_sha256=None)
    proposed = plan.run(args)
    require(proposed["missing"] == 36 and proposed["retained"] == 1, "wrong recovery set")
    snapshot(marked, recovered)
    require(filesystem_sha256(recovered) == args.marked_sha256, "wrong marked clone")
    _, counts = ingest(recovered, ["--surface", str(args.output/"missing")])
    require(counts == (36, 0, 0), "unexpected missing-only import count")
    snapshot(recovered, after)
    # Do not refresh the detector. Verify the original pending relationships.
    args.after = after
    args.after_sha256 = filesystem_sha256(after)
    args.plan_sha256 = proposed["plan_sha256"]
    return plan.run(args)


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("originals", type=Path)
    p.add_argument("out", type=Path, help="new CSV in a private native Linux directory")
    p.add_argument("--pairs", type=Path, required=True, help="24 pinned Winding Bridges transfer files")
    for key in ("owner", "channel", "mark-sha256"):
        p.add_argument("--"+key, required=True)
    a = p.parse_args()
    originals, pairs = stage.checked_path(a.originals), stage.checked_path(a.pairs)
    out = checked_path(a.out, new=True)
    if out.suffix != ".csv" or any(out.is_relative_to(d) for d in (originals, pairs)):
        p.error("supply a new CSV outside both inputs")
    with TemporaryDirectory(dir=out.parent, prefix=".marked-control-") as directory:
        result = exercise(originals, pairs, Path(directory), owner=a.owner,
                          channel=a.channel, mark_sha256=a.mark_sha256)
        receipt = Path(directory)/"result.csv"
        with receipt.open("x", newline="", encoding="utf8") as stream:
            writer = csv.DictWriter(stream, fieldnames=result, lineterminator="\n")
            writer.writeheader()
            writer.writerow(result)
        os.link(receipt, out)
    print(out.read_text(encoding="utf8"))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Marked recovery demo stopped: {exc}") from None

