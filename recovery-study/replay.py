"""Reproduce a failed import and two retries on new private PHerc. 139 stores.

Run inside a checkout containing ../benchmark/native_staging.py. This fixture
accepts no existing store and does not use any proposed recovery planner.
"""
import argparse
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid

import numpy as np
import tifffile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))
from native_staging import (MANIFEST, NAMESPACE, VOLUME, check, ingest,
                            populate_pairs, tool)

FIRST = "20250108000000-on-20250728140407-9.362um-t2.tifxyz"
OLD = uuid.uuid5(NAMESPACE, "patch:output_tifxyz")
NEW = uuid.uuid5(NAMESPACE, "patch:" + FIRST)
XYZ = "091b4a8648658527f7720a65f8813fd71b16fe2d18debad739b5c579b88e5257"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def grid(path):
    planes = [tifffile.imread(path / (k + ".tif"), maxworkers=1) for k in "xyz"]
    a = np.stack(planes, axis=-1)
    check(a.ndim == 3 and a.dtype.kind == "f" and a.itemsize == 4, "expected float32 XYZ")
    return a.astype("<f4", copy=False)


def inputs(raw, tmp):
    subprocess.run([sys.executable, str(ROOT / "source/fetch_meshes139.py"),
                    str(raw), "--verify-only"], check=True)
    staged = tmp / "staged"
    cmd = [sys.executable, str(ROOT / "stage_tifxyz.py"), str(raw), str(staged),
           "--namespace", str(NAMESPACE)]
    subprocess.run(cmd, check=True)
    subprocess.run([*cmd, "--verify"], check=True)
    data = (staged / "staging.json").read_bytes()
    check(sha(data) == MANIFEST, "unexpected staging manifest")
    key = tmp / "folder-key"
    key.mkdir()
    reference = {}
    for entry in json.loads(data)["surfaces"]:
        name = entry["folder"]
        obj = uuid.uuid5(NAMESPACE, "patch:" + name)
        check(str(obj) == entry["uuid"], "unexpected staged UUID")
        shutil.copytree(raw / name, key / name)
        f = key / name / "meta.json"
        meta = json.loads(f.read_bytes())
        check(meta["uuid"] == "output_tifxyz", "unexpected source key")
        meta["uuid"] = name
        f.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf8")
        reference[obj] = (name, meta["scale"], grid(raw / name))
    check(len(reference) == len({sha(g.tobytes()) for _, _, g in reference.values()}) == 37,
          "expected 37 different grids")
    check(sha(reference[NEW][2].tobytes()) == XYZ, "wrong w025 payload")
    return staged, key, reference


def closed(path):
    wal = Path(str(path) + "-wal")
    check(not wal.exists() or not wal.stat().st_size, "database not checkpointed")
    return path


def snapshot(path, expected, reference, pcls, marked=False):
    """Check schema 22 against actual tile bytes and read active pending edges."""
    surfaces, links = {}, {}
    uri = closed(path).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        check(db.execute("PRAGMA user_version").fetchone() == (22,), "unsupported Villa schema")
        check(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "bad SQLite store")
        rows = db.execute("SELECT uuid,kind,state,approval_state FROM objects").fetchall()
        check(all(not s and a == "pending" for _, _, s, a in rows), "unexpected object state")
        kinds = {uuid.UUID(bytes=k): kind for k, kind, _, _ in rows}
        check(kinds == {**dict.fromkeys(expected, "surface"), **dict.fromkeys(pcls, "point_collection")},
              "stored UUIDs differ")
        for raw, name, rev, meta, manifest in db.execute("""
                SELECT o.uuid,o.name,o.storage_ref,o.meta,o.geometry_manifest
                FROM objects o JOIN geometry_revisions g ON g.object_uuid=o.uuid
                AND lower(hex(g.uuid))=replace(o.storage_ref,'-','')
                AND g.manifest=o.geometry_manifest AND lower(hex(g.content_hash))=o.data_checksum
                WHERE o.kind='surface'"""):
            obj = uuid.UUID(bytes=raw)
            folder, scale, a = reference[NEW if obj == OLD else obj]
            desc, metadata = json.loads(manifest), json.loads(meta)
            check(name + ".tifxyz" == folder and desc["attributes"]["scale"] == scale
                  and metadata["coordinates"] == {"volume_uuid": VOLUME, "scale_factor": 1},
                  "wrong name, scale or volume")
            arrays = desc["arrays"]
            has_mark = marked and obj == OLD
            check(set(arrays) == ({"points", "mark"} if has_mark else {"points"}), "wrong channels")
            pts = arrays["points"]
            check(pts["shape"] == list(a.shape) and pts["dtype"] == "<f4" and pts["byte_length"] == a.nbytes
                  and pts["storage"] == {"layout": "tiles", "tile_size": 128, "version": 1},
                  "unknown XYZ storage")
            tiles = (a[y:y+128, x:x+128].tobytes() for y in range(0, len(a), 128)
                     for x in range(0, a.shape[1], 128))
            for token, payload in zip(pts["chunks"], tiles, strict=True):
                stored = db.execute("SELECT data FROM geometry_chunks WHERE hash=?", (bytes.fromhex(token),)).fetchone()
                check(sha(payload) == token and stored == (payload,), "mismatched XYZ tile")
            surfaces[obj] = (rev, sha(a.tobytes()), "uuid_derivation" in metadata["source"])
        check(surfaces.keys() == expected, "missing active revision")
        for edge, a, b, x, y, status, meta, *pos in db.execute("""
                SELECT uuid,a_uuid,b_uuid,a_dependencies,b_dependencies,approval_state,meta,
                       a_anchor_x,a_anchor_y,a_anchor_z,b_anchor_x,b_anchor_y,b_anchor_z
                FROM edges WHERE state=0"""):
            a, b = uuid.UUID(bytes=a), uuid.UUID(bytes=b)
            if a in surfaces:
                a, b, x, y, pos = b, a, y, x, pos[3:] + pos[:3]
            point = json.loads(x)["points"]
            info = json.loads(meta)
            check(not status and a in pcls and b in surfaces and len(point) == 1
                  and point[0]["array"] == "point_ids" and len(point[0]["index"]) == 1
                  and info["detector"]["name"] == "point-collection-surface", "unexpected contact")
            token = (a, point[0]["index"][0])
            check(token not in links, "multiple active contacts for one point")
            links[token] = (edge, b, surfaces[b][1], json.loads(y), pos, info["point_collection_surface"])
    return surfaces, links


def relink(path):
    subprocess.run([tool("vc_object_links"), "--db", str(path), "--author", "A3",
                    "--link-pcl-surfaces"], check=True)


def mark_test(tmp, partial, staged, reference, pcls):
    """Add one synthetic channel before retrying. The two exports use different UUIDs."""
    db = tmp / "marked.vcobj"
    shutil.copyfile(closed(partial), db)
    a = reference[NEW][2]
    y, x = np.where((a >= 0).all(-1) & np.isfinite(a).all(-1))
    i = np.linspace(0, len(y) - 1, 41, dtype=int)
    mark = np.zeros(a.shape[:2], dtype=np.uint8)
    mark[y[i], x[i]] = np.arange(1, 42, dtype=np.uint8)
    file = tmp / "synthetic.tif"
    tifffile.imwrite(file, mark, metadata=None, photometric="minisblack")
    subprocess.run([tool("vc_object_ingest"), "--db", str(db), "--author", "A3",
                    "--surface-channel", str(OLD), "mark", str(file)], check=True)
    prior = snapshot(db, {OLD}, reference, pcls, marked=True)
    check(ingest(db, ["--surface", str(staged)]) == (0, (37, 0, 0)), "retry failed")
    after = snapshot(db, set(reference) | {OLD}, reference, pcls, marked=True)
    check(after[0][OLD] == prior[0][OLD] and after[1] == prior[1], "prior mark revision or links changed")
    rows = []
    for role, obj in (("existing", OLD), ("staged", NEW)):
        out = tmp / (role + ".tifxyz")
        subprocess.run([tool("vc_object_export"), "--db", str(db), "--uuid", str(obj),
                        "--output", str(out)], check=True)
        check(json.loads((out / "meta.json").read_bytes())["uuid"] == str(obj), "wrong exported ID")
        np.testing.assert_array_equal(grid(out), a)
        channel = out / "mark.tif"
        check(channel.is_file() == (obj == OLD), "unexpected mark visibility")
        if channel.is_file():
            actual = tifffile.imread(channel, maxworkers=1)
            np.testing.assert_array_equal(actual, mark, strict=True)
        rows.append(dict(lookup=role, uuid=obj, xyz_sha256=XYZ, mark_present=int(channel.is_file()),
                         nonzero_pixels=41 if channel.is_file() else "", mark_array_sha256=sha(mark.tobytes()) if channel.is_file() else ""))
    return rows


def experiment(raw, pairs, tmp):
    staged, key, ref = inputs(raw, tmp)
    base, partial = tmp / "pairs.vcobj", tmp / "partial.vcobj"
    pcls = populate_pairs(base, pairs, tmp) if pairs else set()
    if pcls:
        shutil.copyfile(closed(base), partial)
    # Make the observed survivor explicit. Other enumerations can retain a different mesh.
    others = sorted(name for name, _, _ in ref.values() if name != FIRST)
    def flags(parent, names):
        return [v for name in names for v in ("--surface", str(parent / name))]
    exit_code, counts = ingest(partial, flags(raw, [FIRST, *others]), expect_collision=True)
    if pcls:
        relink(partial)
    before, prior = snapshot(partial, {OLD}, ref, pcls)
    check(len(prior) == (51 if pcls else 0), "unexpected original contact count")
    imports, effects, clean = [], [], {}
    def receipt(label, code, stats, surfaces):
        n, present, problems = stats
        imports.append(dict(case=label, exit=code, added=n, already_present=present, problems=problems,
                            surfaces=len(surfaces), distinct_xyz=len({s[1] for s in surfaces.values()}),
                            staged_ids=len(surfaces.keys() & ref.keys()),
                            derivation_records=sum(s[2] for s in surfaces.values()),
                            existing_w025_preserved=int(surfaces.get(OLD) == before[OLD]) if OLD in surfaces else ""))
    receipt("original_partial", exit_code, counts, before)
    for label, source, retry, expected in [
        ("fresh_staged", ["--surface", str(staged)], False, set(ref)),
        ("fresh_folder_key", ["--surface", str(key)], False, set(ref)),
        ("retry_staged", ["--surface", str(staged)], True, set(ref) | {OLD}),
        ("retry_folder_key", ["--surface", str(key)], True, set(ref) | {OLD}),
        ("retry_other_36", flags(staged, others), True, (set(ref) - {NEW}) | {OLD}),
    ]:
        db = tmp / (label + ".vcobj")
        if retry or pcls:
            shutil.copyfile(closed(partial if retry else base), db)
        code, stats = ingest(db, source)
        surfaces, edges = snapshot(db, expected, ref, pcls)
        check(stats == (len(expected)-int(retry), 0, 0), "unexpected ingest totals")
        check(edges == (prior if retry else {}), "import changed links")
        if retry:
            check(surfaces[OLD] == before[OLD], "existing object changed")
        receipt(label, code, stats, surfaces)
        if not pcls or label == "retry_folder_key":
            continue
        relink(db)
        current, links = snapshot(db, expected, ref, pcls)
        check(current == surfaces and len(links) == 2446, "relink coverage changed")
        if label == "fresh_staged":
            clean = links
        check(links.keys() == clean.keys() and all(v[2:] == clean[k][2:] for k, v in links.items()),
              "different physical contacts")
        check(prior.keys() <= links.keys(), "lost original points")
        changed = sum(v[2] != links[k][2] for k, v in prior.items())
        check(changed == 8, "unexpected target changes")
        kept = sum(v[0] == links[k][0] for k, v in prior.items()) if retry else ""
        if label == "retry_other_36":
            check(kept == 43, "unexpected retained edge count")
        effects.append(dict(case=label, original_points=len(prior), refreshed_contacts=len(links),
                            equal_clean_contacts=len(clean), original_points_on_changed_grid=changed,
                            retained_edge_uuids=kept, contacts_on_existing=sum(v[1] == OLD for v in links.values()),
                            contacts_on_staged_w025=sum(v[1] == NEW for v in links.values())))
    tables = {"imports.csv": imports, "mark.csv": mark_test(tmp, partial, staged, ref, pcls)}
    if pcls:
        tables["relink.csv"] = effects
    return tables


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("originals", type=Path)
    p.add_argument("out", type=Path, help="new report directory, outside all inputs")
    p.add_argument("--pairs", type=Path, help="optional verified 24-site transfer results")
    a = p.parse_args()
    if a.out.exists() or a.out.is_symlink() or not a.out.parent.is_dir():
        p.error("use a new report directory in an existing parent")
    if any(a.out.resolve().is_relative_to(f.resolve()) for f in (a.originals, a.pairs) if f):
        p.error("keep the report outside the input trees")
    with tempfile.TemporaryDirectory(prefix="native-retry-") as tmp:
        tables = experiment(a.originals.resolve(), a.pairs.resolve() if a.pairs else None, Path(tmp))
    a.out.mkdir()
    for name, rows in tables.items():
        with (a.out / name).open("x", newline="", encoding="utf8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        print(name, len(rows), "rows verified")


if __name__ == "__main__":
    main()
