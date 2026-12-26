"""Replay raw and staged imports for a separate three-mesh target frame."""
import argparse
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import uuid


NS = uuid.UUID("212d67e5-823b-5a4f-978e-c8d42180cc89")
VOLUME = "20250821151531"
MANIFEST = "3eee4b25d0e0af98578a09e1bd151953d0539f367e3417274c1f6ac2cf0cdde7"


def verify(raw, staged):
    data = (staged/"staging.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != MANIFEST:
        raise ValueError("expected the documented three-mesh reference inventory")
    rows = json.loads(data)["surfaces"]
    names = {r["folder"] for r in rows}
    for root in [raw, staged]:
        extras = set() if root == raw else {"staging.json"}
        if {child.name for child in root.iterdir()} != names | extras:
            raise ValueError("unexpected file or missing directory")
        for row in rows:
            folder = root/row["folder"]
            if folder.is_symlink() or not folder.is_dir():
                raise ValueError("expected a regular input directory")
            files = dict(row["files"])
            if root == raw:
                files["meta.json"] = row["original_meta_sha256"]
            if not all(f.is_file() and not f.is_symlink() for f in folder.iterdir()):
                raise ValueError("unexpected links or subdirectories")
            actual = {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.iterdir()}
            if actual != files:
                raise ValueError("unexpected mesh payloads")
    return rows


def trial(folder, store, arm, expected):
    command = ["vc_object_ingest", "--db", str(store), "--author", "three-mesh-check",
               "--derive-uuids", str(NS), "--volume-uuid", VOLUME, "--scale-factor", "1",
               "--surface", str(folder)]
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(proc.stdout.decode("utf8", errors="replace"))
    with closing(sqlite3.connect(store.resolve().as_uri()+"?mode=ro", uri=True)) as con:
        if con.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("store integrity check failed")
        rows = con.execute("SELECT uuid,kind FROM objects").fetchall()
    if (len(rows) != len(expected) or {uuid.UUID(bytes=k) for k,_ in rows} != expected
            or any(kind!="surface" for _,kind in rows) or proc.returncode != int(arm=="original")):
        raise RuntimeError("unexpected native object set or exit status")
    return dict(scroll="PHerc0841", volume=VOLUME, arm=arm, inputs=3, exit_code=proc.returncode,
                surfaces=len(rows), exact_uuid_set=True, integrity_check="ok")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("originals", "staged", "out"):
        p.add_argument(key, type=Path)
    a = p.parse_args()
    if not shutil.which("vc_object_ingest"):
        p.error("put Villa 54e1f07 vc_object_ingest on PATH")
    if not a.out.parent.is_dir() or a.out.suffix != ".csv" or a.out.exists() or any(
            a.out.resolve().is_relative_to(f.resolve()) for f in (a.originals, a.staged)):
        p.error("provide a new CSV path outside inputs, parent must exist")
    mesh = verify(a.originals, a.staged)
    raw_ids = {uuid.uuid5(NS,"patch:"+r["source_uuid"]) for r in mesh}
    staged_ids = {uuid.uuid5(NS,"patch:"+r["folder"]) for r in mesh}
    if (len(raw_ids),len(staged_ids)) != (1,3):
        raise ValueError("source predictions changed")
    with tempfile.TemporaryDirectory(dir=a.out.resolve().parent) as tmp:
        root = Path(tmp)
        records = [trial(a.originals.resolve(),root/"raw.vcobj","original",raw_ids),
                   trial(a.staged.resolve(),root/"staged.vcobj","staged",staged_ids)]
    verify(a.originals, a.staged)
    with a.out.open("x",newline="",encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=records[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    main()

