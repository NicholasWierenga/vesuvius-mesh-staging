"""Rebuild or check the three pinned PHerc. 841 source directories.

Run with --fetch to retrieve 1,814,424 public bytes into a NEW directory.
Without --fetch this command only checks the existing originals, offline.
The source files retain the common placeholder. Do not import them as staged copies.
"""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import tempfile
from uuid import UUID, uuid5


BASE = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/"
PIN = "d9c5f5a1a08ff73732f4012eefc2d06214ada634b9154a340df80300daeda969"
XYZ = ("x.tif", "y.tif", "z.tif")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def pins():
    doc = json.loads(Path(__file__).with_name("frame841.json").read_bytes())
    if digest(doc) != PIN:
        raise ValueError("frame841.json changed")
    ns = uuid5(UUID("a5c3a13b-4d71-44f1-b964-458d78b2a834"), doc["sample"])
    if str(ns) != doc["namespace"]:
        raise ValueError("unexpected survey namespace")
    for row in doc["meshes"]:
        stamps = [[row["files"][k]["bytes"], row["files"][k]["etag"]] for k in XYZ]
        if digest(stamps) != row["xyz_signature"]:
            raise ValueError("XYZ object signature mismatch")
    return doc


def check_registry(doc, folder):
    def read(name):
        with (folder / name).open(encoding="utf8", newline="") as f:
            return {r["root"]: r for r in csv.DictReader(f)}

    meta = read("roots.csv")
    groups = {}
    for key, r in read("signatures.csv").items():
        if r["scroll"] in ("PHerc0841", "PHerc1447") and r["kind"] == "tifxyz-transformed":
            groups.setdefault((r["scroll"], r["volume"]), []).append(r)
    choices = []
    for frame, rows in groups.items():
        cost = sum(int(r["xyz_bytes"]) + int(meta[r["root"]]["nbytes"]) for r in rows)
        if len(rows) >= 3 and cost <= 80_000_000 and not any(r["sidecars"] for r in rows):
            choices.append((cost, frame))
    chosen = doc["sample"], doc["volume"]
    if not choices or min(choices) != (doc["total_bytes"], chosen):
        raise ValueError("selection does not match the recorded cohort")
    expected = {r["root"]: r for r in groups[chosen]}
    if set(expected) != {r["root"] for r in doc["meshes"]}:
        raise ValueError("root set changed")
    for r in doc["meshes"]:
        source = expected[r["root"]]
        if (source["meta_sha256"] != r["files"]["meta.json"]["sha256"]
                or source["xyz_signature"] != r["xyz_signature"]):
            raise ValueError("registry signature mismatch")


def regular(path, is_dir):
    s = path.lstat()
    kind = stat.S_ISDIR if is_dir else stat.S_ISREG
    if not kind(s.st_mode) or getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"expected a plain local path: {path}")


def validate(raw, spec):
    if len(raw) != spec["bytes"] or sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("object size or digest mismatch")


def check(directory, doc):
    regular(directory, True)
    if {p.name for p in directory.iterdir()} != {Path(r["root"]).name for r in doc["meshes"]}:
        raise ValueError("unexpected directory contents")
    for row in doc["meshes"]:
        folder = directory / Path(row["root"]).name
        regular(folder, True)
        if {p.name for p in folder.iterdir()} != set(row["files"]):
            raise ValueError(f"unexpected files in {folder}")
        for name, spec in row["files"].items():
            p = folder / name
            regular(p, False)
            validate(p.read_bytes(), spec)


def retrieve(out, doc):
    import requests

    if os.path.lexists(out):
        raise FileExistsError(f"refusing to overwrite {out}")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp, requests.Session() as session:
        session.mount("https://", requests.adapters.HTTPAdapter(pool_connections=1, pool_maxsize=1))
        root = Path(tmp) / "originals"
        root.mkdir()
        for row in doc["meshes"]:
            folder = root / Path(row["root"]).name
            folder.mkdir()
            for name, spec in row["files"].items():
                url = BASE + row["root"] + name
                headers = {"If-Match": '"' + spec["etag"] + '"'}
                with session.get(url, headers=headers, allow_redirects=False, stream=True,
                                 timeout=(8, 30)) as response:
                    if response.status_code != 200 or response.headers.get("ETag", "").strip('"') != spec["etag"]:
                        raise ValueError(f"source is unavailable or its ETag changed: {url}")
                    data = response.raw.read(spec["bytes"] + 1, decode_content=True)
                validate(data, spec)
                with (folder / name).open("xb") as f:
                    f.write(data)
        check(root, doc)
        if os.path.lexists(out):
            raise FileExistsError(f"destination appeared during retrieval: {out}")
        root.rename(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", type=Path, help="private folder with an existing parent")
    parser.add_argument("--registry", type=Path, help="verify selection using the frozen survey CSVs")
    parser.add_argument("--fetch", action="store_true")
    a = parser.parse_args()
    doc = pins()
    if a.registry:
        check_registry(doc, a.registry)
    out = Path.cwd() / a.directory
    for folder in reversed(out.parents):
        regular(folder, True)
    if a.fetch:
        retrieve(out, doc)
    check(out, doc)
    print(f"Verified {len(doc['meshes'])} originals on volume {doc['volume']}.")
    print("Namespace", doc["namespace"])


if __name__ == "__main__":
    main()
