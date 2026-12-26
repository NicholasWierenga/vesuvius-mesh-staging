"""Reproduce the local-folder import comparison in two disposable Villa stores.

Use Villa 54e1f07 with vc_object_ingest on PATH. The optional --pairs replay
also requires vc_object_links and the 24 original transfer JSONs. See NATIVE.md.
No pre-existing database is opened. The original arm deliberately examines a
partial import, only to measure the consequences of an identity collision.
"""
import argparse
from collections import defaultdict
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid


ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = uuid.UUID("92f90373-5de6-48f0-860d-a5b35027df1a")
VOLUME = "20250728140407"
MANIFEST = "eaef6f75abfa10d277747c582677abedfa3765e1e3ffbb0171fca722ee17670d"
POINT_INPUTS = "a3bc5b82eb17383953c1b02c1dfba1257839108db7ae26c6bc7e7c1c36ad6483"


def tool(name):
    binary = shutil.which(name)
    if not binary:
        raise FileNotFoundError(f"expected the pinned native tool {name} on PATH")
    return binary


def check(condition, problem):
    if not condition:
        raise ValueError(problem)


def ingest(db, sources, expect_collision=False):
    command = [tool("vc_object_ingest"),"--db",str(db),"--author","A3",
               "--derive-uuids",str(NAMESPACE),"--volume-uuid",VOLUME,"--scale-factor","1",*sources]
    r = subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors="replace")
    counts = re.findall(r"^(\d+) ingested, (\d+) already in the store, (\d+) problems",
                        r.stdout,flags=re.MULTILINE)
    totals = tuple(map(sum,zip(*[tuple(map(int,row)) for row in counts])))
    if expect_collision:
        check(r.returncode==1 and totals==(1,36,36), "unexpected original import outcome: "+r.stderr[-500:])
    elif r.returncode or len(totals)!=3 or totals[1:]!=(0,0):
        raise RuntimeError("native ingest failed: "+r.stderr[-800:])
    return r.returncode,totals


def populate_pairs(db, results, scratch):
    """Use the exact geometry and 24 review-export keys from the transfer run."""
    rows = json.loads(Path(__file__).with_name("bridge-documents.json").read_bytes())
    raw = json.dumps(rows,sort_keys=True,separators=(",",":")).encode()
    check(hashlib.sha256(raw).hexdigest()==POINT_INPUTS,"changed point input list")
    flags, expected = [], set()
    for row in rows:
        f = results/f'transfer-{row["site"]:02d}.json'
        doc = json.loads(f.read_bytes())
        check(doc.get("vc_pointcollections_json_version")=="1","unexpected point collection format")
        cols = doc["collections"]
        payload = {k:c["points"] for k,c in cols.items()}
        body = json.dumps(payload,sort_keys=True,allow_nan=False).encode()
        check(len(cols)==row["count"] and hashlib.sha256(body).hexdigest()==row["point_set_sha256"],
              f"unexpected source points in {f.name}")
        copy = scratch/(row["stem"]+".json")
        check(not copy.exists(), "nonunique document stem")
        for key, group in cols.items():
            check(not group.get("uuid") and group["winding_is_absolute"] is False,
                  "unexpected object ID or absolute annotation")
            expected.add(uuid.uuid5(NAMESPACE,f"point_collection:{copy.stem}:{key}"))
        shutil.copyfile(f,copy)
        flags += ["--point-collections",str(copy)]
    status, counts = ingest(db,flags)
    check(counts==(2423,0,0) and len(expected)==2423 and not status,
          "unexpected native collection count")
    return expected


def inspect(db, expected, staged, arm):
    """Read the pinned schema only after the CLI has closed and checkpointed."""
    wal = Path(str(db)+"-wal")
    check(not wal.exists() or not wal.stat().st_size, "database is still active")
    data = defaultdict(list)
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as con:
        with con:
            check(con.execute("PRAGMA quick_check").fetchall()==[("ok",)],"SQLite quick_check failed")
            objects = {b:kind for b,kind in con.execute("SELECT uuid,kind FROM objects")}
            surfaces = {uuid.UUID(bytes=b) for b,t in objects.items() if t=="surface"}
            points = {uuid.UUID(bytes=b) for b,t in objects.items() if t=="point_collection"}
            check(points==expected and len(objects)==len(points)+len(surfaces),
                  "unexpected point objects or other stored inputs")
            if arm=="original":
                target = {uuid.uuid5(NAMESPACE,"patch:output_tifxyz")}
            else:
                target = {uuid.UUID(s["uuid"]) for s in staged["surfaces"]}
            check(surfaces==target,"native surface identities do not match")
            for a,b,meta in con.execute("SELECT a_uuid,b_uuid,meta FROM edges"):
                if objects[a]=="point_collection":
                    a,b = b,a
                check(objects[a]=="surface" and objects[b]=="point_collection",
                      "unexpected link endpoints")
                item = json.loads(meta)
                check(item["detector"]["name"]=="point-collection-surface","unexpected detector")
                data[b].append(a)
    check(all(1<=len(a)<=2 for a in data.values()),"unexpected repeated point attachments")
    return dict(surfaces=len(surfaces),collections=len(points),
                linked_points=sum(map(len,data.values())) if points else None,
                linked_surfaces=len({x for a in data.values() for x in a}) if points else None,
                linked_collections=len(data) if points else None,
                single_contact=sum(len(v)==1 for v in data.values()) if points else None,
                two_same_surface=sum(len(v)==2 and v[0]==v[1] for v in data.values()) if points else None,
                two_different_surfaces=sum(len(set(v))==2 for v in data.values()) if points else None)


def experiment(raw, scratch, results=None):
    subprocess.run([sys.executable,str(ROOT/"source/fetch_meshes139.py"),str(raw),"--verify-only"],check=True)
    staged = scratch/"staged"
    stage = [sys.executable,str(ROOT/"stage_tifxyz.py"),str(raw),str(staged),"--namespace",str(NAMESPACE)]
    subprocess.run(stage,check=True)
    subprocess.run([*stage,"--verify"],check=True)
    manifest = (staged/"staging.json").read_bytes()
    check(hashlib.sha256(manifest).hexdigest()==MANIFEST,"unexpected staging manifest")
    base = scratch/"base.vcobj"
    expected = set()
    if results:
        expected = populate_pairs(base,results,scratch)
        wal = Path(str(base)+"-wal")
        check(not wal.exists() or not wal.stat().st_size,"uncheckpointed base")
    rows = []
    for arm,folder in (("original",raw),("staged",staged)):
        db = scratch/(arm+".vcobj")
        if results:
            shutil.copyfile(base,db)
        status, (count,duplicates,problems) = ingest(db,["--surface",str(folder)],arm=="original")
        if results:
            subprocess.run([tool("vc_object_links"),"--db",str(db),"--author","A3",
                            "--link-pcl-surfaces"],check=True)
        stats = inspect(db,expected,json.loads(manifest),arm)
        check(stats["surfaces"]==count,"stored and reported surface counts differ")
        rows.append(dict(arm=arm,ingest_exit=status,already_present=duplicates,problems=problems,**stats))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("originals",type=Path,help="the 37 pinned local mesh folders")
    p.add_argument("out",type=Path,help="new CSV outside both input trees, parent must exist")
    p.add_argument("--pairs",type=Path,help="optional complete Winding Bridges transfer result directory")
    args = p.parse_args()
    if args.out.suffix!=".csv" or args.out.exists() or not args.out.parent.is_dir():
        p.error("provide a new CSV path inside an existing output directory")
    if any(args.out.resolve().is_relative_to(root.resolve()) for root in (args.originals,args.pairs) if root):
        p.error("output must lie outside the input trees")
    with tempfile.TemporaryDirectory(dir=args.out.resolve().parent,prefix="native-staging-") as tmp:
        rows = experiment(args.originals.resolve(),Path(tmp),args.pairs)
    with args.out.open("x",newline="",encoding="utf8") as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(args.out.read_text(encoding="utf8"))


if __name__=="__main__":
    main()
