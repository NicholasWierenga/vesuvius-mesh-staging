"""Small PHerc. 800 and 814 local-folder controls. Use isolated scratch paths only."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import urllib.request
import uuid

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "stage_tifxyz.py"
BASE = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/"
FAMILY = uuid.UUID("a5c3a13b-4d71-44f1-b964-458d78b2a834")
VOLUMES = {"PHerc0800": "20250521135224", "PHerc0814": "20260521123630"}
HASHES = {"controls": "6ec93cacbbcdeecfc7694e99887a50c4bedda10b08d641d2684cd02ef607911b",
          "roots": "c34e6590ed46e4e000a7f94ba7e913252aa5aa40f4143e888e38185dc6b2cd54"}


def records(name):
    data = (HERE / "registry" / (name+".csv")).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != HASHES[name]:
        raise ValueError("unexpected registry snapshot")
    return list(csv.DictReader(io.StringIO(data.decode())))


def stage(src, out, ns, *flags, reject=None):
    cmd = [sys.executable, "-B", str(CLI), str(src), str(out), "--namespace", str(ns), *flags]
    proc = subprocess.run(cmd, text=True, capture_output=True)
    if reject:
        if not proc.returncode or reject not in proc.stderr or out.exists():
            raise ValueError("expected safe refusal for " + reject)
    else:
        if proc.returncode:
            raise RuntimeError(proc.stderr)
        subprocess.run([*cmd, "--verify"], check=True)


def prepare(work, cache, fetch):
    """Fetch five folders at recorded checksums. A given payload is fetched once."""
    roots = {r["root"]: r for r in records("roots")}
    controls = records("controls")
    work.mkdir(parents=True, exist_ok=False)
    for r in controls[:4]+controls[-1:]:
        root = r["root"]
        src = roots[root]
        group = src["scroll"] if src["kind"] == "tifxyz-transformed" else "alias"
        name = root.rstrip("/").split("/")[-1] if group != "alias" else "normalized-copy.tifxyz"
        folder = work/group/"original"/name
        folder.mkdir(parents=True)
        for key in ("meta.json", "x.tif", "y.tif", "z.tif"):
            wanted = src["sha256"] if key == "meta.json" else r[key[0]+"_sha256"]
            data = cache.get(wanted)
            if data is None:
                if not fetch:
                    raise ValueError(f"missing pinned object {wanted}, use --fetch")
                with urllib.request.urlopen(BASE+root+key, timeout=30) as reply:
                    data = reply.read(1_000_001)
            if hashlib.sha256(data).hexdigest() != wanted:
                raise ValueError("checksum mismatch")
            cache[wanted] = data
            (folder/key).write_bytes(data)
    for scroll in VOLUMES:
        ns = uuid.uuid5(FAMILY, scroll)
        src = work/scroll/"original"
        options = []
        if scroll == "PHerc0814":
            stage(src, work/scroll/"rejected", ns, "--placeholder", "out", reject="negative x or y")
            options = ["--placeholder", "out", "--allow-negative-xy"]
        stage(src, work/scroll/"staged", ns, *options)

    ns = uuid.uuid5(FAMILY, "PHerc0800")
    first = sorted((work/"PHerc0800"/"original").iterdir())[0]
    alias = work/"alias"/"original"
    shutil.copytree(first, alias/first.name)
    # The normalized export and the mapped one have identical XYZ. Renaming
    # a disposable copy supplies a .tifxyz suffix for this diagnostic.
    stage(alias, work/"alias"/"rejected", ns, reject="duplicate geometry")
    # A naive per-folder override admits the same grid twice. This deliberately
    # unsafe control is confined to a synthetic comparison folder and scratch DB.
    naive = work/"alias"/"naive"
    shutil.copytree(alias, naive)
    for folder in naive.iterdir():
        path = folder/"meta.json"
        doc = json.loads(path.read_bytes())
        doc["uuid"] = str(uuid.uuid5(ns, "patch:"+folder.name))
        path.write_text(json.dumps(doc), encoding="utf8")

    # Deliberately seed one existing identity in a copy of the 800 pair.
    mixed = work/"canonical"/"mixed"
    shutil.copytree(first.parent, mixed)
    path = mixed/first.name/"meta.json"
    doc = json.loads(path.read_bytes())
    doc["uuid"] = str(uuid.uuid5(ns, "synthetic-existing-identity"))
    path.write_text(json.dumps(doc), encoding="utf8")
    stage(mixed, work/"canonical"/"staged", ns)
    if path.read_bytes() != (work/"canonical"/"staged"/first.name/"meta.json").read_bytes():
        raise RuntimeError("existing canonical metadata changed")


def native(work):
    """Only ingest fresh two-mesh folders in newly created databases."""
    exe = shutil.which("vc_object_ingest")
    if exe is None:
        raise RuntimeError("put the pinned vc_object_ingest on PATH")
    output = work/"native"
    output.mkdir(exist_ok=False)
    rows = []
    for group, method in [("PHerc0800", "original"), ("PHerc0800", "staged"),
                          ("PHerc0814", "original"), ("PHerc0814", "staged"),
                          ("alias", "original"), ("alias", "naive"), ("canonical", "staged")]:
        scroll = group if group in VOLUMES else "PHerc0800"
        ns = uuid.uuid5(FAMILY, scroll)
        inputs = work/group/method
        folders = sorted(inputs.glob("*.tifxyz"))
        if len(folders) != 2:
            raise ValueError("expected two meshes")
        ids = set()
        for directory in folders:
            key = json.loads((directory/"meta.json").read_bytes())["uuid"]
            ids.add(uuid.uuid5(ns, "patch:"+key) if key in ("output_tifxyz", "out") else uuid.UUID(key))
        tag = group+"-"+method
        db = output/(tag+".vcobj")
        cmd = [exe, "--db", str(db), "--author", "offline-two-mesh-control",
               "--derive-uuids", str(ns), "--volume-uuid", VOLUMES[scroll],
               "--scale-factor", "1", "--surface", str(inputs)]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (output/(tag+".log")).write_bytes(proc.stdout)
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True) as reader:
            if reader.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise RuntimeError("invalid scratch store")
            objects = reader.execute("SELECT uuid,kind FROM objects").fetchall()
        expected_code = int(method == "original")
        if (proc.returncode != expected_code or len(objects) != 2-expected_code or
                any(kind != "surface" for _, kind in objects) or
                {uuid.UUID(bytes=k) for k, _ in objects} != ids):
            raise RuntimeError(f"unexpected native result in {tag}, inspect private log")
        rows.append(dict(scroll=scroll, volume=VOLUMES[scroll], case=group, method=method,
                         directories=2, exit_code=proc.returncode, surfaces=len(objects),
                         distinct_xyz_grids=1 if group == "alias" else 2))
        print(tag, proc.returncode, len(objects), flush=True)
    with (output/"native-pairs.csv").open("x", newline="", encoding="utf8") as f:
        out = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--fetch", action="store_true", help="prepare isolated inputs, uses public data")
    g.add_argument("--native", action="store_true", help="use prepared inputs in empty stores")
    a = p.parse_args()
    if a.fetch:
        prepare(a.work, {}, True)
    else:
        native(a.work)

