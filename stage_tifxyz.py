"""Stage tifxyz surface copies with stable identities, without modifying a source or store."""
import argparse
import hashlib
import json
import math
import os
from collections import Counter
from pathlib import Path
import re
import shutil
import stat
import tempfile
import unicodedata
import uuid

import numpy as np
import tifffile

PLACEHOLDER = "output_tifxyz"
MANIFEST = "staging.json"
REQUIRED = {"meta.json", "x.tif", "y.tif", "z.tif"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checked_path(path, *, new=False):
    """Check every component before resolving. Call only on quiescent local trees."""
    if ".." in path.parts:
        # Permit conventional relative paths, but do not let '..' mask a symlink.
        current = Path.cwd()
        for part in path.parts:
            current = current / part
            if part != ".." and os.path.lexists(current):
                check_kind(current)
    path = Path(os.path.abspath(path))
    for item in reversed(path.parents):
        check_kind(item, directory=True)
    if new:
        if os.path.lexists(path):
            raise FileExistsError(f"will not overwrite {path}")
    else:
        check_kind(path, directory=True)
    return path


def check_kind(path, directory=None):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"links and reparse points are unsupported: {path}")
    if directory is not None:
        required = stat.S_ISDIR if directory else stat.S_ISREG
        if not required(info.st_mode):
            raise ValueError(f"expected a {'directory' if directory else 'regular file'}: {path}")


def entries(folder, *, surfaces):
    result = {}
    seen = set()
    for child in sorted(folder.iterdir(), key=lambda p: p.name):
        name = child.name
        key = unicodedata.normalize("NFKC", name).casefold()
        device = key.split(".")[0].rstrip(" ")
        if (key in seen or not key or key[-1] in " ." or
                (surfaces and (key.startswith(".") or key.startswith(" "))) or
                any(unicodedata.category(c) in ("Cf", "Cc", "Cs") for c in name) or
                re.search(r'[\x00-\x1f<>:"/\\|?*]', key) or
                re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]|conin\$|conout\$", device)):
            raise ValueError(f"ambiguous or nonportable name: {child}")
        seen.add(key)
        if surfaces and name == MANIFEST:
            raise ValueError(f"unexpected manifest in input: {child}")
        check_kind(child, directory=surfaces)
        if surfaces and (not name.endswith(".tifxyz") or name == ".tifxyz"):
            raise ValueError(f"expected a named .tifxyz folder: {child}")
        if not surfaces and key in REQUIRED and name not in REQUIRED:
            raise ValueError(f"noncanonical input filename: {name}")
        result[name] = child
    return result


def checked_uuid(value):
    if not isinstance(value, str):
        raise ValueError("expected UUID text")
    parsed = uuid.UUID(value)
    if str(parsed) != value or parsed.variant != uuid.RFC_4122:
        raise ValueError(f"expected a lowercase RFC UUID: {value!r}")
    return parsed


def parse(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key {key!r}")
            result[key] = value
        return result

    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    json.dumps(obj, allow_nan=False)
    return obj


def allowed_key(key):
    if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", key)
            or re.fullmatch("[a-fA-F0-9]{32}", key.replace("-", ""))
            or re.fullmatch(".{8}-.{4}-.{4}-.{4}-.{12}", key)):
        raise ValueError(f"expected a short non-UUID placeholder key: {key!r}")
    return key


def volume_hint(meta):
    if "volume" not in meta:
        return None
    token = str(meta["volume"])
    m = re.match(r"([0-9]{14})(?=$|[-_.])", token)
    if not m:
        raise ValueError("unrecognized metadata volume, verify the coordinate frame")
    return m[1]


def metadata(raw, name, namespace, extras):
    meta = parse(raw)
    if meta.get("type") != "seg" or meta.get("format") != "tifxyz":
        raise ValueError(f"{name}: expected type seg and format tifxyz")
    scale = meta.get("scale")
    if (not isinstance(scale, list) or len(scale) != 2 or
            not all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in scale)):
        raise ValueError(f"{name}: expected two positive scale values")
    source = meta.get("uuid")
    if source != PLACEHOLDER and source not in extras:
        return source, str(checked_uuid(source)), raw
    if "uuid_derivation" in meta:
        raise ValueError(f"{name}: ambiguous UUID provenance on placeholder")
    # Match Villa's default identity when the metadata UUID is absent.
    new = str(uuid.uuid5(namespace, "patch:" + name))
    # Only replace the UUID token. Keep even unrelated numeric spellings and whitespace.
    text = raw.decode("utf-8")
    decoder = json.JSONDecoder()
    pos = text.index("{") + 1

    def skip_space(start):
        return re.compile(r"\s*").match(text, start).end()

    # Parsing has already checked syntax and key uniqueness. Skip entire values
    # to avoid changing identically named nested provenance fields.
    while True:
        key, end = decoder.raw_decode(text, skip_space(pos))
        start = skip_space(skip_space(end)+1)
        _, end = decoder.raw_decode(text, start)
        if key == "uuid":
            break
        pos = skip_space(end)+1
    changed = (text[:start] + json.dumps(new) + text[end:]).encode("utf-8")
    if parse(changed) != {**meta, "uuid": new}:
        raise ValueError(f"{name}: cannot replace the placeholder unambiguously")
    return source, new, changed


def geometry(files, allow_negative_xy=False):
    """Conservative duplicate detection, independent of grid order, borders and sidecars."""
    arrays = []
    for axis in "xyz":
        path = files[axis + ".tif"]
        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            if (len(tif.pages) != 1 or len(page.shape) != 2 or
                    page.dtype.kind != "f" or page.dtype.itemsize != 4 or
                    min(page.shape) < 1 or math.prod(page.shape) > 8_000_000 or
                    int(page.tags.valueof("Orientation", 1)) != 1):
                raise ValueError(f"expected one unrotated 2-D float32 grid up to 8M pixels: {path}")
            data = page.asarray(maxworkers=1)
            if arrays and data.shape != arrays[0].shape:
                raise ValueError(f"coordinate grid shapes differ: {path}")
            arrays.append(data)
    xyz = np.stack(arrays, axis=-1).reshape(-1, 3)
    # Match Villa Geometry.hpp validSurfacePoint. Refuse partial sentinels
    # instead of letting an importer silently drop them. A transformed mesh
    # may extend past the XY origin. Require explicit review of that case.
    good = (xyz != -1).all(axis=1) & (xyz[:, 2] > 0)
    if (not good.any() or not np.isfinite(xyz).all() or
            not (xyz[~good] == -1).all()):
        raise ValueError(f"expected finite XYZ with positive z or full -1 triples: {path.parent}")
    valid = xyz[good]
    if not allow_negative_xy and (valid[:, :2] < 0).any():
        raise ValueError(f"negative x or y: review the frame before --allow-negative-xy: {path.parent}")
    valid[valid == 0] = 0.  # Normalize signed zero.
    order = np.lexsort((valid[:, 2], valid[:, 1], valid[:, 0]))
    digest = sha(valid[order].astype("<f4", copy=False).tobytes())
    return digest, list(arrays[0].shape), len(valid)


def plan(source, namespace, extras, allow_negative_xy=False):
    records, changes = [], {}
    by_uuid, by_geometry = {}, {}
    for name, folder in entries(source, surfaces=True).items():
        files = entries(folder, surfaces=False)
        if not REQUIRED.issubset(files):
            raise ValueError(f"{name}: missing {sorted(REQUIRED - files.keys())}")
        raw = files["meta.json"].read_bytes()
        old, final, changed = metadata(raw, name, namespace, extras)
        volume = volume_hint(parse(raw))
        if final in by_uuid:
            raise ValueError(f"UUID collision: {name} and {by_uuid[final]}")
        by_uuid[final] = name
        hashes = {n: file_hash(p) for n, p in files.items()}
        if hashes["meta.json"] != sha(raw):
            raise ValueError(f"source metadata changed: {name}")
        digest, shape, count = geometry(files, allow_negative_xy)
        if digest in by_geometry:
            other, similar = by_geometry[digest]
            why = "identical files" if hashes == similar else "same XYZ samples"
            raise ValueError(f"duplicate geometry ({why}): {name} and {other}")
        by_geometry[digest] = (name, hashes.copy())
        hashes["meta.json"] = sha(changed)
        changes[name] = changed
        records.append(dict(folder=name, source_uuid=old, uuid=final,
                            action="derived" if old != final else "preserved",
                            original_meta_sha256=sha(raw), files=hashes,
                            geometry_sha256=digest, shape_yx=shape, xyz_count=count))
        if volume:
            records[-1]["volume_hint"] = volume
    counts = Counter(row["source_uuid"] for row in records)
    for key in extras:
        if counts[key] < 2:
            raise ValueError(f"extra placeholder {key!r} must repeat in this batch")
    if not records:
        raise ValueError("no .tifxyz directories")
    return dict(schema_version=1, namespace=str(namespace), surfaces=records), changes


def check_prior(paths, current):
    """Only trusted local manifests are in scope. No file named in them is opened."""
    names, identities, shapes = set(), set(), set()
    segments, frames = set(), set()

    def record(row):
        if not isinstance(row, dict):
            raise ValueError("invalid prior entry")
        name = row.get("folder")
        if (not isinstance(name, str) or not name.endswith(".tifxyz") or
                "/" in name or "\\" in name):
            raise ValueError("invalid prior folder")
        key = unicodedata.normalize("NFKC", name).casefold()
        ident = str(checked_uuid(row.get("uuid")))
        old = row.get("source_uuid")
        if row.get("action") == "derived":
            allowed_key(old)
            expected = str(uuid.uuid5(uuid.UUID(current["namespace"]), "patch:" + name))
        elif row.get("action") == "preserved":
            expected = str(checked_uuid(old))
        else:
            raise ValueError(f"bad prior UUID action: {name}")
        if ident != expected:
            raise ValueError(f"prior UUID disagrees with source identity: {name}")
        digest = row.get("geometry_sha256")
        files = row.get("files")
        shape = row.get("shape_yx")
        count = row.get("xyz_count")
        if (not isinstance(shape, list) or len(shape) != 2 or
                not all(type(n) is int and n > 0 for n in shape) or
                type(count) is not int or not 0 < count <= math.prod(shape) <= 8_000_000):
            raise ValueError(f"bad grid dimensions: {name}")
        if not isinstance(files, dict) or not REQUIRED.issubset(files):
            raise ValueError(f"missing prior file inventory: {name}")
        for h in (digest, row.get("original_meta_sha256"), *files.values()):
            if not isinstance(h, str) or not re.fullmatch("[a-f0-9]{64}", h):
                raise ValueError(f"bad prior checksum: {name}")
        if key in names or ident in identities or digest in shapes:
            raise ValueError(f"folder, UUID or geometry repeats a prior batch: {name}")
        # Named exports can carry hints even when the metadata omit the frame.
        # A transformed copy may move every XYZ but still represent the same segment.
        segment = re.match(r"([0-9]{14})(?=$|[-_.])", key)
        if segment:
            if segment[1] in segments:
                raise ValueError(f"repeated source segment {segment[1]}, inspect frame variants")
            segments.add(segment[1])
        frames.update(re.findall(r"-on-([0-9]{14})(?=$|[-_.])", key))
        if "volume_hint" in row:
            hint = row["volume_hint"]
            if not isinstance(hint, str) or not re.fullmatch(r"[0-9]{14}", hint):
                raise ValueError(f"invalid volume hint: {name}")
            frames.add(hint)
        if len(frames) > 1:
            raise ValueError(f"different volume frames in one namespace: {sorted(frames)}")
        names.add(key)
        identities.add(ident)
        shapes.add(digest)

    for supplied in paths:
        path = checked_path(supplied.parent)/supplied.name
        check_kind(path, directory=False)
        prior = parse(path.read_bytes())
        if (type(prior.get("schema_version")) is not int or prior.get("schema_version") != 1 or
                prior.get("namespace") != current["namespace"] or
                not isinstance(prior.get("surfaces"), list) or not prior["surfaces"]):
            raise ValueError(f"unexpected prior schema, namespace or inputs: {path}")
        for row in prior["surfaces"]:
            record(row)
    for row in current["surfaces"]:
        record(row)


def manifest_bytes(info):
    return (json.dumps(info, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def check_tree(folder, info, *, original=False):
    names = {r["folder"] for r in info["surfaces"]}
    if not original:
        names.add(MANIFEST)
        check_kind(folder/MANIFEST, directory=False)
        if (folder/MANIFEST).stat().st_nlink != 1:
            raise ValueError("staging manifest must be an independent file")
        if (folder/MANIFEST).read_bytes() != manifest_bytes(info):
            raise ValueError(f"manifest differs: {folder}")
    if {f.name for f in folder.iterdir()} != names:
        raise ValueError(f"unexpected directory contents: {folder}")
    for row in info["surfaces"]:
        child = folder / row["folder"]
        check_kind(child, directory=True)
        members = entries(child, surfaces=False)
        if not original and any(f.stat().st_nlink != 1 for f in members.values()):
            raise ValueError(f"expected independent staged copies: {child}")
        actual = {n: file_hash(f) for n, f in members.items()}
        expected = row["files"].copy()
        if original:
            expected["meta.json"] = row["original_meta_sha256"]
        if actual != expected:
            raise ValueError(f"file inventory or checksum changed: {child}")


def stage(source, dest, info, changes):
    with tempfile.TemporaryDirectory(prefix=".tifxyz-", dir=dest.parent) as tmp:
        root = Path(tmp) / "complete"
        root.mkdir()
        for row in info["surfaces"]:
            name = row["folder"]
            (root/name).mkdir()
            for filename in row["files"]:
                target = root / name / filename
                with target.open("xb") as writer:
                    if filename == "meta.json":
                        writer.write(changes[name])
                    else:
                        with (source/name/filename).open("rb") as reader:
                            shutil.copyfileobj(reader, writer, length=1024*1024)
        (root/MANIFEST).write_bytes(manifest_bytes(info))
        check_tree(root, info)
        check_tree(source, info, original=True)
        if os.path.lexists(dest):
            raise FileExistsError(f"destination appeared during staging: {dest}")
        root.rename(dest)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("source", type=Path, help="folder containing only .tifxyz folders")
    p.add_argument("output", type=Path, nargs="?", help="new folder with an existing parent")
    p.add_argument("--namespace", required=True, help="stable lowercase dataset UUID")
    p.add_argument("--prior", action="append", type=Path, default=[],
                   help="earlier staging.json in this dataset, repeat for separate batches")
    p.add_argument("--placeholder", action="append", default=[], metavar="KEY",
                   help="additional reviewed non-UUID key, must repeat in this batch")
    p.add_argument("--allow-negative-xy", action="store_true",
                   help="accept reviewed out-of-frame XY values, never partial -1 triples")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="preflight only, omit output")
    group.add_argument("--verify", action="store_true", help="verify an existing staged result")
    args = p.parse_args(argv)
    if args.check != (args.output is None):
        p.error("provide output except when using --check")
    try:
        source = checked_path(args.source)
        namespace = checked_uuid(args.namespace)
        if args.output is not None:
            dest = checked_path(args.output, new=not args.verify)
            if source.is_relative_to(dest) or dest.is_relative_to(source):
                raise ValueError("keep input and output in separate trees")
        extras = tuple(allowed_key(key) for key in args.placeholder)
        info, changes = plan(source, namespace, extras, args.allow_negative_xy)
        check_prior(args.prior, info)
        if args.verify:
            check_tree(dest, info)
        elif not args.check:
            stage(source, dest, info, changes)
        rows = info["surfaces"]
        derived = sum(r["action"] == "derived" for r in rows)
        print(f"{'Checked' if args.check else 'Verified' if args.verify else 'Staged'} "
              f"{len(rows)} surfaces. {derived} derived, {len(rows)-derived} preserved.")
    except (ValueError, OSError, OverflowError, IndexError, RuntimeError) as exc:
        p.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()

