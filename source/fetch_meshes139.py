"""Fetch or verify the 37 original PHerc. 139 t2 meshes in a private directory.

Examples:
    python source/fetch_meshes139.py ../originals --fetch
    python source/fetch_meshes139.py ../originals --cache ../cache --fetch
    python source/fetch_meshes139.py ../originals --verify-only

The optional read-only cache stores files by SHA-256. Only --fetch allows
network access. This command preserves the repeated placeholder metadata.
Use separate, stable local trees without symlinks or reparse points.
"""

import argparse
from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from urllib.parse import urlsplit


MANIFEST = Path(__file__).with_name("mesh_sources139.json")
PIN = "da05cec7ede584729626021bc997aa350cde4fc41f469674e390b95fa8ede336"
HOST = "vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com"
FILES = ("meta.json", "x.tif", "y.tif", "z.tif")


def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON key")
    return obj


def read_manifest():
    doc = json.loads(MANIFEST.read_bytes(), object_pairs_hook=unique)
    data = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(data).hexdigest() != PIN:
        raise ValueError("unrecognized mesh_sources139.json")
    meshes = doc["meshes"]
    if doc["volume"] != "20250728140407" or len(meshes) != 37:
        raise ValueError("expected 37 meshes on volume 20250728140407")
    for folder, files in meshes.items():
        if (not re.fullmatch(r"[0-9]{14}-on-20250728140407-9\.362um-t2\.tifxyz", folder)
                or set(files) != set(FILES)):
            raise ValueError(f"unexpected mesh layout for {folder}")
        for filename, record in files.items():
            if (not isinstance(record["sha256"], str)
                    or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
                    or type(record["bytes"]) is not int or record["bytes"] <= 0):
                raise ValueError(f"invalid checksum or size for {folder}/{filename}")
            url = urlsplit(record["url"])
            path = (rf"/PHerc0139/segments/{folder[:14]}-w[0-9]{{3}}_[0-9]+/mesh/"
                    + re.escape(f"{folder}/{filename}"))
            if (url.scheme != "https" or url.netloc != HOST or url.query or url.fragment
                    or not re.fullmatch(path, url.path)):
                raise ValueError(f"unexpected source URL for {folder}/{filename}")
    return meshes


def checked(data, record):
    if len(data) != record["bytes"] or hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError(f"byte count or SHA-256 mismatch for {record['url']}")
    if record["url"].endswith("/meta.json"):
        meta = json.loads(data, object_pairs_hook=unique)
        if meta.get("format") != "tifxyz" or meta.get("uuid") != "output_tifxyz":
            raise ValueError(f"expected original metadata for {record['url']}")
    return data


def download(connection, record):
    """One public S3 host, sequential requests and no redirects."""
    target = urlsplit(record["url"]).path
    for attempt in range(3):
        try:
            connection.request("GET", target)
            with connection.getresponse() as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status} for {record['url']}")
                return checked(response.read(record["bytes"] + 1), record)
        except (http.client.HTTPException, OSError):
            connection.close()
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def local_entry(path, *, directory):
    info = path.lstat()
    if (path.is_symlink() or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"linked paths and reparse points are unsupported: {path}")
    if directory and not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(f"expected directory: {path}")
    if not directory and not stat.S_ISREG(info.st_mode):
        raise ValueError(f"expected regular file: {path}")
    return info


def local_directory(path, *, allow_missing=False):
    """Return a normalized absolute path and its deepest existing directory."""
    # Check the original traversal so a linked component cannot hide before '..'.
    if ".." in path.parts:
        current = Path.cwd()
        for part in path.parts:
            current = current / part
            if part != ".." and os.path.lexists(current):
                local_entry(current, directory=True)
    path = Path(os.path.abspath(path))
    for part in (*reversed(path.parents), path):
        try:
            local_entry(part, directory=True)
        except FileNotFoundError:
            if allow_missing:
                return path, part.parent
            raise
    return path, path


def verify(root, meshes):
    """Check every directory, filename, byte count, checksum and placeholder."""
    root, _ = local_directory(root)
    if {p.name for p in root.iterdir()} != set(meshes):
        raise ValueError(f"expected exactly the original 37 mesh directories under {root}")
    for folder, files in meshes.items():
        directory = root / folder
        local_entry(directory, directory=True)
        if {p.name for p in directory.iterdir()} != set(FILES):
            raise ValueError(f"unexpected file set under {directory}")
        for filename, record in files.items():
            path = directory / filename
            if local_entry(path, directory=False).st_size != record["bytes"]:
                raise ValueError(f"wrong-sized file {path}")
            checked(path.read_bytes(), record)


def materialize(out, meshes, cache=None, fetch=False):
    if os.path.lexists(out):
        raise FileExistsError(f"refusing to overwrite {out}, use --verify-only to check it")
    parent, existing = local_directory(out.parent, allow_missing=True)
    out = parent / out.name
    if cache is not None:
        cache, _ = local_directory(cache)
        if (out.is_relative_to(cache) or cache.is_relative_to(out)
                or any(folder.samefile(cache) for folder in (existing, *existing.parents))):
            raise ValueError("keep output outside the read-only digest cache")
    # Stage the entire missing suffix, including absent parents. A failed read
    # or verification must not create any part of the requested destination.
    suffix = out.relative_to(existing).parts
    destination = existing / suffix[0]
    reused = 0
    with tempfile.TemporaryDirectory(prefix=".mesh139-", dir=existing) as tmp:
        tree = Path(tmp) / "complete"
        root = tree.joinpath(*suffix[1:])
        root.mkdir(parents=True)
        # Constructing an HTTPSConnection does not connect. Only download() sends a request.
        with closing(http.client.HTTPSConnection(HOST, timeout=45)) as session:
            for folder, files in meshes.items():
                directory = root / folder
                directory.mkdir()
                for filename, record in files.items():
                    src = cache / record["sha256"] if cache is not None else None
                    if src is not None and os.path.lexists(src):
                        if local_entry(src, directory=False).st_size != record["bytes"]:
                            raise ValueError(f"wrong cached size for {src.name}")
                        data = checked(src.read_bytes(), record)
                        reused += 1
                    elif fetch:
                        data = download(session, record)
                    else:
                        raise FileNotFoundError(
                            f"missing {record['sha256']} in cache for {folder}/{filename}, "
                            "use --fetch to read missing files from the public bucket")
                    with (directory / filename).open("xb") as f:
                        f.write(data)
        verify(root, meshes)
        local_directory(existing)
        if os.path.lexists(destination):
            raise FileExistsError(f"destination appeared during preparation: {destination}")
        tree.rename(destination)
    return reused


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out", type=Path, help="new private directory, or existing originals for --verify-only")
    p.add_argument("--cache", type=Path, help="optional existing read-only SHA-256 file cache")
    p.add_argument("--fetch", action="store_true", help="download missing originals from public S3")
    p.add_argument("--verify-only", action="store_true", help="verify existing originals offline")
    args = p.parse_args()
    if args.verify_only and (args.fetch or args.cache is not None):
        p.error("--verify-only takes only the path to the original directory")
    try:
        meshes = read_manifest()
        records = [item for group in meshes.values() for item in group.values()]
        size = sum(item["bytes"] for item in records)
        if args.verify_only:
            verify(args.out, meshes)
        else:
            count = materialize(args.out, meshes, args.cache, args.fetch)
            print(f"Read {count} cached files and downloaded {len(records)-count}.")
        print(f"Verified {len(meshes)} original meshes, {len(records)} files, {size:,} bytes.")
        print("All 37 metadata files retain output_tifxyz. Stage a copy before importing.")
    except (OSError, ValueError, http.client.HTTPException) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
