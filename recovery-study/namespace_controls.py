"""Controlled operator errors with fixed PHerc. 139 inputs. Run next to replay.py."""
import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid

from replay import NAMESPACE, VOLUME, check, closed, ingest, inputs, snapshot, tool


def exercise(raw, tmp):
    staged, key, reference = inputs(raw, tmp)
    bare = tmp / "bare"
    shutil.copytree(raw, bare)
    for meta in bare.glob("*.tifxyz/meta.json"):
        data = json.loads(meta.read_bytes())
        del data["uuid"]
        meta.write_text(json.dumps(data) + "\n", encoding="utf8")
    base = tmp / "base.vcobj"
    check(ingest(base, ["--surface", str(staged)]) == (0, (37, 0, 0)), "failed clean baseline")
    correct = set(reference)
    snapshot(base, correct, reference, set())
    # Deliberately change the IMPORT argument while keeping the same staged files.
    other = uuid.uuid5(NAMESPACE, "controlled-namespace-change")
    extra = {uuid.uuid5(other, "patch:" + row[0]): row for row in reference.values()}
    # Rebuild a separate fresh store only from Villa's native exports.
    # Names and current XYZ are checked, with no project history copied.
    restored = tmp / "exports"
    restored.mkdir()
    for obj, (folder, _, _) in reference.items():
        out = restored / folder
        subprocess.run([tool("vc_object_export"), "--db", str(base), "--uuid", str(obj),
                        "--output", str(out)], stdout=subprocess.DEVNULL, check=True)
        check(json.loads((out / "meta.json").read_bytes())["uuid"] == str(obj),
              "native export changed object identity")
    for name, root, ns, repeat, expected in [
        ("delete_then_derive", bare, NAMESPACE, False, correct),
        ("delete_no_derivation", bare, None, False, set()),
        ("folder_key_no_derivation", key, None, False, set()),
        ("staged_no_derivation", staged, None, False, correct),
        ("native_exports_no_derivation", restored, None, False, correct),
        ("folder_key_same_namespace", key, NAMESPACE, True, correct),
        ("folder_key_changed_namespace", key, other, True, correct | extra.keys()),
        ("staged_changed_namespace", staged, other, True, correct),
    ]:
        db = tmp / (name + ".vcobj")
        if repeat:
            shutil.copyfile(closed(base), db)
        cmd = [tool("vc_object_ingest"), "--db", str(db), "--author", "study", "--no-progress",
               "--volume-uuid", VOLUME, "--scale-factor", "1", "--surface", str(root)]
        if ns:
            cmd.extend(["--derive-uuids", str(ns)])
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        counts = re.findall(r"^(\d+) ingested, (\d+) already in the store, (\d+) problems", r.stdout, re.M)
        check(len(counts) == 1, "missing native totals")
        n, existing, errors = map(int, counts[0])
        added = len(expected) - (37 if repeat else 0)
        check((n, existing, errors) == (added, 37-added if repeat else 0, 37-added)
              and r.returncode == int(bool(errors)), "unexpected native outcome")
        surfaces, _ = snapshot(db, expected, reference | extra, set())
        yield dict(case=name, exit=r.returncode, ingested=n, already=existing, problems=errors,
                   active=len(surfaces), unique_grids=len({s[1] for s in surfaces.values()}),
                   canonical=len(correct & surfaces.keys()), native_derivation=sum(s[2] for s in surfaces.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    if (a.out.exists() or a.out.is_symlink() or not a.out.parent.is_dir() or a.out.suffix != ".csv"
            or a.out.resolve().is_relative_to(a.originals.resolve())):
        parser.error("use a new CSV path outside the input tree")
    with tempfile.TemporaryDirectory(prefix="namespace-study-") as root:
        rows = list(exercise(a.originals.resolve(), Path(root)))
    with a.out.open("x", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
