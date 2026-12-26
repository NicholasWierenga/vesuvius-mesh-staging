"""Run a missing-only recovery exercise against new, disposable native Villa stores.

No argument accepts a database. The original batch failure is intentional.
"""
from argparse import ArgumentParser, Namespace
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from benchmark.native_staging import NAMESPACE, ingest, populate_pairs, tool
from . import inventory, recover, verify, contact_changes


ROOT = Path(__file__).resolve().parents[1]
NS = str(NAMESPACE)


def snapshot(db, target):
    """Copy only a disposable store owned by this process after the CLI closes."""
    for suffix in ("-wal","-shm","-journal"):
        if Path(str(db)+suffix).exists():
            raise ValueError("CLI left a database sidecar, refusing to take a snapshot")
    before = inventory.filesystem_sha256(db)
    with db.open("rb") as src, target.open("xb") as dest:
        shutil.copyfileobj(src, dest, 1024*1024)
    if before != inventory.filesystem_sha256(target) or before != inventory.filesystem_sha256(db):
        raise ValueError("snapshot changed")


def exercise(originals, private, pairs=None, reader="cli"):
    """The private directory must be newly created, empty and under exclusive control."""
    if any(private.iterdir()):
        raise ValueError("use a new empty workspace")
    subprocess.run([sys.executable, "-B", str(ROOT/"source/fetch_meshes139.py"),
                    str(originals), "--verify-only"], check=True)
    staged = private/"staged"
    subprocess.run([sys.executable, "-B", str(ROOT/"stage_tifxyz.py"), str(originals),
                    str(staged), "--namespace", NS], check=True)
    partial, recovered = private/"partial.vcobj", private/"recovered.vcobj"
    if pairs:
        populate_pairs(partial, pairs, private)
    # Control the first item for reproducibility without telling the planner which survived.
    ordered = sorted(originals.glob("*.tifxyz"))
    flags = [argument for folder in ordered for argument in ("--surface",str(folder))]
    ingest(partial, flags, expect_collision=True)

    def refresh(store):
        subprocess.run([tool("vc_object_links"),"--db",str(store),"--author","offline-replay",
                        "--link-pcl-surfaces"],check=True)

    def capture(store, label):
        path, receipt = private/(label+".vcobj"), private/(label+".json")
        snapshot(store,path)
        sha = inventory.inventory(path, staged, NS, receipt, reader=reader)
        return path, receipt, sha

    def plan(capture, label):
        path, receipt, sha = capture
        dest = private/label
        args = Namespace(stage=staged, inventory=receipt, output=dest, namespace=NS,
                         snapshot=path, inventory_sha256=sha, verify_ready=False)
        with redirect_stdout(StringIO()):
            recover.recover(args)
            args.verify_ready = True
            recover.recover(args)
        return dest, (dest/"plan.json").read_bytes()

    if pairs:
        refresh(partial)
    before = capture(partial,"before")
    output, proposal = plan(before, "proposal")
    if len(json.loads(proposal)["additions"]) != 36:
        raise ValueError("expected 36 missing grids")
    snapshot(before[0],recovered)
    _, counts = ingest(recovered, ["--surface", str(output/"missing")])
    if counts != (36,0,0):
        raise ValueError("unexpected import count")
    after = capture(recovered,"after")
    audit = verify.verify(before[1].read_bytes(),after[1].read_bytes(),proposal,
                          verify.sha(proposal))
    done, second = plan(after, "repeat")
    if (done/"missing").exists() or json.loads(second)["additions"]:
        raise ValueError("second plan is not empty")
    verify.verify(after[1].read_bytes(),after[1].read_bytes(),second,verify.sha(second))
    result = {k:audit[k] for k in ("retained_surfaces","added_surfaces","total_surfaces",
                                  "preserved_point_collections","preserved_relationships")}
    result["second_plan_additions"] = 0
    if pairs:
        refresh(recovered)
        final = capture(recovered,"after-refresh")
        changes = contact_changes.compare(json.loads(after[1].read_bytes()),
                                          json.loads(final[1].read_bytes()))
        result.update({k:changes[k] for k in ("retained_same","switched_winners","no_longer_linked",
                                              "newly_linked","ambiguous_keys","unresolved_keys")})
    return result


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("originals", type=Path)
    p.add_argument("out", type=Path, help="new CSV in an existing private folder")
    p.add_argument("--pairs", type=Path, help="optional pinned 24-site Winding Bridges results")
    p.add_argument("--reader", choices=("cli","schema22"), default="cli")
    a = p.parse_args()
    out = a.out.resolve()
    if a.out.is_symlink() or out.exists() or not out.parent.is_dir() or out.suffix!=".csv" or any(
            out.is_relative_to(d.resolve()) for d in (a.originals,a.pairs) if d):
        p.error("supply a new CSV outside the inputs")
    with TemporaryDirectory(dir=out.parent, prefix=".recovery-test-") as tmp:
        result = exercise(a.originals.resolve(), Path(tmp), a.pairs, a.reader)
    with out.open("x", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=result, lineterminator="\n")
        writer.writeheader()
        writer.writerow(result)
    print(out.read_text(encoding="utf8"))


if __name__=="__main__":
    main()

