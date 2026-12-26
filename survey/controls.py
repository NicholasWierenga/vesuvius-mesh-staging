"""Check public object signatures and three real control sets after incidence.py."""
from collections import defaultdict
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import argparse
from xml.etree import ElementTree as ET

import numpy as np
import requests
import tifffile

from incidence import BASE, SCROLLS, fetch, table, summary, by_scroll

XYZ = ("x.tif","y.tif","z.tif")
EXAMPLES = [
    ("PHerc0800","20250521135224","tifxyz-transformed","20251028222030","20251029010146"),
    ("PHerc0814","20260521123630","tifxyz-transformed","20250928235954","20260225160055"),
    ("PHerc1447","20250521151220","tifxyz","20250502180708","20250502183421"),
]


def inventory(s,cache,prefix):
    cache.mkdir(exist_ok=True)
    f=cache/(sha256(prefix.encode()).hexdigest()+".json")
    if not f.exists():
        contents={}
        token=None
        while True:
            args={"list-type":"2","prefix":prefix,"max-keys":200}
            if token: args["continuation-token"]=token
            with s.get(BASE,params=args,timeout=25,stream=True) as r:
                r.raise_for_status()
                blob=r.raw.read(200_001,decode_content=True)
                if len(blob)>200_000: raise ValueError("Truncated object listing")
            root=ET.fromstring(blob)
            for item in root.findall("{*}Contents"):
                name=item.findtext("{*}Key")
                if not name.startswith(prefix): raise ValueError("Unexpected object root")
                if name.lower().endswith((".tif",".tiff","meta.json")):
                    contents[name]=[int(item.findtext("{*}Size")),item.findtext("{*}ETag").strip('"')]
            token=root.findtext("{*}NextContinuationToken")
            if not token: break
        with f.open("x",encoding="utf8") as out: json.dump(contents,out,sort_keys=True)
    return json.loads(f.read_bytes())


def signature(row,objects):
    items={k[len(row["root"]):]:v for k,v in objects.items() if k.startswith(row["root"])}
    coord=[items.get(k) for k in XYZ]
    if not all(coord): raise ValueError("Missing XYZ at "+row["root"])
    stamp=sha256(json.dumps(coord,separators=(",",":")).encode()).hexdigest()
    extra=sorted(set(items)-{"meta.json",*XYZ})
    return dict(scroll=row["scroll"],segment=row["segment"],kind=row["kind"],volume=row["volume"],
                root=row["root"],xyz_signature=stamp,xyz_bytes=sum(z[0] for z in coord),
                sidecars="|".join(extra),source_uuid=row["source_uuid"],meta_sha256=row["sha256"])


def measure(s,r):
    if int(r["xyz_bytes"])>2_000_000: raise ValueError("Control exceeds transfer limit")
    blobs=[fetch(s,r["root"]+k,1_000_000) for k in XYZ]
    grid=np.stack([tifffile.imread(BytesIO(x),maxworkers=1) for x in blobs],axis=-1)
    assert grid.ndim==3 and grid.dtype==np.float32 and grid.shape[-1]==3
    valid=np.isfinite(grid).all(-1) & (grid>=0).all(-1) & (grid[:,:,2]>0)
    assert valid.any() and not r["sidecars"]
    digest=sha256(grid.astype("<f4",copy=False).tobytes()).hexdigest()
    return dict(root=r["root"],uuid=r["source_uuid"],rows=grid.shape[0],columns=grid.shape[1],
                positive_z_finite=int(valid.sum()),bytes=sum(map(len,blobs)),grid_sha256=digest,
                **{k+"_sha256":sha256(b).hexdigest() for k,b in zip("xyz",blobs)})


def recount(out):
    def read(name):
        with (out/name).open(encoding="utf8",newline="") as stream:
            return list(csv.DictReader(stream))
    roots=read("roots.csv")
    for path, function in [("incidence.csv",summary),("scrolls.csv",by_scroll)]:
        assert read(path)==[{k:str(v) for k,v in r.items()} for r in function(roots)]
    by_key={q["root"]:q for q in roots}
    listings=read("signatures.csv")
    assert len(by_key)==len(roots)==len(listings)==189
    groups=defaultdict(list)
    for row in listings:
        src=by_key[row["root"]]
        assert row["meta_sha256"]==src["sha256"] and not row["sidecars"]
        groups[row["xyz_signature"]].append(row)
    pairs=[g for g in groups.values() if len(g)>1]
    assert len(pairs)==49
    for a,b in pairs:
        assert {a["kind"],b["kind"]}=={"tifxyz-normalized","tifxyz-transformed"}
        assert all(a[k]==b[k] for k in ("scroll","segment","volume","meta_sha256"))
    cases=read("controls.csv")
    keys=("grid_sha256","x_sha256","y_sha256","z_sha256")
    assert len(cases)==7 and all(cases[0][k]==cases[-1][k] for k in keys)
    for n in (0,2,4):
        a,b=cases[n:n+2]
        assert int(a["positive_z_finite"])>0 and int(b["positive_z_finite"])>0
        assert (a["uuid"]==b["uuid"])==(n!=4)
        assert all(a[k]!=b[k] for k in keys)
    print("Verified all frame and scroll totals, 49 alias signatures, 7 sampled grid records.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--recount",action="store_true",help="Verify saved CSVs without network requests")
    args=parser.parse_args()
    out=args.out
    if args.recount:
        recount(out)
        return
    with (out/"roots.csv").open(encoding="utf8",newline="") as f:
        rows=list(csv.DictReader(f))
    assert all(r["scroll"] in SCROLLS and r["root"].startswith(r["scroll"]+"/segments/") for r in rows)
    results=[]
    with requests.Session() as s:
        listings={}
        for r in rows:
            prefix=r["root"].split("/mesh/")[0]+"/mesh/"
            if prefix not in listings:
                listings[prefix]=inventory(s,out/"listing",prefix)
            results.append(signature(r,listings[prefix]))
        index=defaultdict(list)
        for r in results: index[r["xyz_signature"]].append(r)
        identical=[g for g in index.values() if len(g)>1]
        print("Listed",len(listings),"mesh folders",len(results),"roots",len(identical),
              "groups with matching XYZ file size and ETag triples",
              sum(len(set(r["segment"] for r in g))>1 for g in identical),"cross segment")
        table(out/"signatures.csv",results)
        controls=[]
        for scroll,volume,kind,a,b in EXAMPLES:
            for segment in (a,b):
                r,=[row for row in results if (row["scroll"],row["volume"],row["kind"],row["segment"])
                     == (scroll,volume,kind,segment)]
                controls.append(measure(s,r))
        r,=[row for row in results if row["scroll"]=="PHerc0800" and
            row["segment"]==EXAMPLES[0][3] and row["kind"]=="tifxyz-normalized"]
        controls.append(measure(s,r))
    table(out/"controls.csv",controls)
    for r in controls:
        print(r["root"].split("/")[0],r["uuid"],r["rows"],r["columns"],r["positive_z_finite"],r["grid_sha256"][:15])
    print("Total TIFF bytes",sum(r["bytes"] for r in controls))
    recount(out)


if __name__=="__main__":
    main()
