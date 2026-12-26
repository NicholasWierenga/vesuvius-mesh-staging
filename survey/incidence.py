"""Read-only census of eight preselected public, ESRF-only scrolls. Requires requests."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from uuid import UUID, uuid5

import requests

BASE = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/"
SCROLLS = "PHerc0211 PHerc0306B PHerc0343 PHerc0800 PHerc0814 PHerc0841 PHerc1447 PHercMAN5".split()
KINDS = ("tifxyz","tifxyz-flattened","tifxyz-normalized","tifxyz-transformed")
CATALOG_SHA = "0a354596fb522753a1099151794b5b86b0090317c6813d78ebc1846549238876"
FAMILY = UUID("a5c3a13b-4d71-44f1-b964-458d78b2a834")


def fetch(session, key, limit=2_000_000):
    for attempt in range(3):
        try:
            with session.get(BASE+key, stream=True, timeout=30) as r:
                r.raise_for_status()
                b=r.raw.read(limit+1,decode_content=True)
                if len(b)>limit:
                    raise ValueError("Size limit exceeded")
                return b
        except requests.RequestException:
            if attempt==2: raise
            time.sleep(1+attempt)


def entries(catalog):
    for scroll in SCROLLS:
        sample = catalog["samples"][scroll]
        assert sample["sample"]["properties"]["type"]=="scroll"
        for seg in sorted(sample["segments"].values(),key=lambda z:z["long_id"]):
            for d in seg["data"]:
                if d["type"] not in KINDS: continue
                if (d["properties"] or {}).get("superseded_by"): continue
                for origin in d["origins"]:
                    root=origin["path"].rstrip("/")+"/"
                    if not root.startswith(scroll+"/segments/"): continue
                    if not any(r["url"]=="s3://vesuvius-challenge-open-data" and
                               r["usage"]=="public-read" for r in origin["access_roots"]): continue
                    volume=(d["parameters"] or {}).get("target_volume",seg["original_volume_id"])
                    yield dict(scroll=scroll,segment=seg["id"],kind=d["type"],volume=volume,
                               original=seg["original_volume_id"],root=root)


def read_meta(item,session,cache):
    root=item["root"]
    file=cache/(sha256(root.encode()).hexdigest()+".json")
    if not file.exists():
        data=fetch(session,root+"meta.json")
        json.loads(data)
        with file.open("xb") as f: f.write(data)
    data=file.read_bytes()
    m=json.loads(data)
    u=m.get("uuid")
    u=u if isinstance(u,str) else ""
    key=u or root.split("/")[-2]
    canonical=bool(re.fullmatch(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}",u))
    ns=uuid5(FAMILY,item["scroll"])
    predicted=UUID(u) if canonical else uuid5(ns,"patch:"+key)
    descriptor=lambda k: json.dumps(m.get(k),separators=(",",":"))
    return dict(**item,source_uuid=u,uuid_kind="canonical" if canonical else ("legacy" if u else "folder"),
                expected_object=str(predicted),bbox=descriptor("bbox"),scale=descriptor("scale"),
                sha256=sha256(data).hexdigest(),nbytes=len(data))


def table(path,rows):
    with path.open("x",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summary(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[(r["scroll"],r["kind"],r["volume"])].append(r)
    for (scroll,kind,volume),g in sorted(groups.items()):
        counts=Counter(r["expected_object"] for r in g)
        names=set(r["root"].split("/")[-2] for r in g)
        yield dict(scroll=scroll,kind=kind,volume=volume,roots=len(g),
                   segments=len(set(r["segment"] for r in g)),folder_names=len(names),
                   output_tifxyz=sum(r["source_uuid"]=="output_tifxyz" for r in g),
                   canonical=sum(r["uuid_kind"]=="canonical" for r in g),
                   distinct_ids=len(counts),colliding_roots=sum(v for v in counts.values() if v>1),
                   excess=len(g)-len(counts),distinct_bounds=len(set(r["bbox"] for r in g)))


def by_scroll(rows):
    for scroll in SCROLLS:
        local=[r for r in rows if r["scroll"]==scroll]
        native=[r for r in local if r["kind"] in KINDS[:2]]
        norm=[r for r in local if r["kind"]==KINDS[2]]
        mapped=[r for r in local if r["kind"]==KINDS[3]]
        grouped=list(summary(mapped))
        original=[r for r in mapped if r["original"]==r["volume"]]
        same=list(summary(original))
        yield dict(scroll=scroll,segments=len(set(r["segment"] for r in local)),roots=len(local),
            original_or_flattened=len(native),original_ids=len(set(r["expected_object"] for r in native)),
            normalized=len(norm),mapped=len(mapped),output_tifxyz_mapped=sum(
                r["source_uuid"]=="output_tifxyz" for r in mapped),
            out_mapped=sum(r["source_uuid"]=="out" for r in mapped),
            target_frames=len(grouped),multiple_segments=sum(r["segments"]>1 for r in grouped),
            repeated_id_frames=sum(r["excess"]>0 for r in grouped),
            within_frame_excess=sum(r["excess"] for r in grouped),
            mapped_to_source=len(original),mapped_to_source_excess=sum(r["excess"] for r in same))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--catalog",type=Path,help="Use a cached uncompressed metadata.json")
    p.add_argument("--roots",type=Path,help="Replay the exact recorded public paths after a registry change")
    args=p.parse_args()
    if args.catalog and args.roots: p.error("Choose one source list")
    cache=args.out/"meta"
    cache.mkdir(exist_ok=True,parents=True)
    with requests.Session() as session:
        if args.roots:
            with args.roots.open(newline="",encoding="utf8") as f: expected=list(csv.DictReader(f))
            planned=[{k:r[k] for k in ("scroll","segment","kind","volume","original","root")}
                     for r in expected]
            if any(r["scroll"] not in SCROLLS or not r["root"].startswith(r["scroll"]+"/segments/")
                   or ".." in r["root"] for r in planned):
                raise ValueError("Unexpected source path")
        else:
            cat=args.catalog.read_bytes() if args.catalog else fetch(session,"metadata.json",95_000_000)
            digest=sha256(cat).hexdigest()
            print("Catalog bytes and SHA-256",len(cat),digest,flush=True)
            if digest!=CATALOG_SHA:
                raise ValueError("Registry changed. Use --roots to replay the recorded cohort.")
            planned=list(entries(json.loads(cat)))
        assert len({r["root"] for r in planned})==len(planned)
        rows=[]
        for i,item in enumerate(planned,1):
            rows.append(read_meta(item,session,cache))
            if args.roots and rows[-1]["sha256"]!=expected[i-1]["sha256"]:
                raise ValueError("Source metadata changed. Take a new snapshot.")
            if i%40==0: print(i,len(planned),"metadata objects",flush=True)
    table(args.out/"roots.csv",rows)
    table(args.out/"incidence.csv",list(summary(rows)))
    table(args.out/"scrolls.csv",list(by_scroll(rows)))
    print(len(rows),"roots",sum(r["nbytes"] for r in rows),"metadata bytes")
    print((args.out/"incidence.csv").read_text())


if __name__=="__main__":
    main()
