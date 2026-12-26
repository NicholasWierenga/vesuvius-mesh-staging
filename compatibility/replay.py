"""Offline Villa compatibility check. Accept only the pinned public fixtures.

Use a trusted matching pair of Villa executables on PATH. All stores, edits
and exports live in a disposable directory. No existing store is accepted.
"""
import argparse
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import uuid

import numpy as np
import tifffile

ROOT = Path(__file__).resolve().parents[1]
RELEASES = {"f7756c7": 17, "54e1f07": 22}
W00 = "20260220213127-on-20250821151531-9.366um.tifxyz"
HELPER = "b7bb19d46f72f96f5e2d96e899004bedcf093cb09bb2e5062879792b0f619f16"
TURN = "PHerc0139_t025"
MARK = "3de67ec22189303aad8b6d19fd829928aae0bf2cdac0ab6a916f1aa7a25689cd"
FILES = {
    "mark.tif": "6410d54ccc87b43c9352e3f205e1a327927832b7c4a8ed8979e9911fd03b5630",
    "meta.json": "a27798a15f7561001a091b62470239fb3cbf51780a1d53333c4878019bab1577",
    "x.tif": "bacb4587d6be1081025c1c1c27199e2f35a3a46aa87aba95d69a87ae47ac36ec",
    "y.tif": "ff6132548961079c649f8f04027a20d3cebddb80f0e1472a1341ea6b6e312b89",
    "z.tif": "2a168768b5a15c4808166693d48d034de0c361552adf18b1569886ed732373a2",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def copy_source(src, dst, hashes):
    require(src.is_dir() and not src.is_symlink(), "expected a local source directory")
    require({p.name for p in src.iterdir()} == set(hashes), "unexpected source inventory")
    dst.mkdir(parents=True)
    for name, digest in hashes.items():
        require(Path(name).name == name, "unexpected file name")
        path = src / name
        require(path.is_file() and not path.is_symlink(), "expected a regular input file")
        data = path.read_bytes()
        require(sha256(data).hexdigest() == digest, "wrong fixture file " + name)
        (dst / name).write_bytes(data)


def writer(helper, tmp):
    # Load Hyojun Kwon's unmodified, pinned MIT-licensed Python module from a
    # checked copy. Its command-line main, rendering and inference never run.
    require(helper.is_file() and not helper.is_symlink(), "expected a regular helper file")
    code = helper.read_bytes().replace(b"\r\n", b"\n")
    require(sha256(code).hexdigest() == HELPER, "unexpected segment_ink.py digest")
    path = tmp / "segment_ink.py"
    path.write_bytes(code)
    return runpy.run_path(str(path))["write_store_folder"]


def read(path):
    return json.loads(path.read_bytes())


def pixels(path):
    return tifffile.imread(path, maxworkers=1)


def geometry(folder):
    a = np.stack([pixels(folder / (k + ".tif")) for k in "xyz"], axis=-1)
    require(a.ndim == 3 and a.dtype.kind == "f" and a.itemsize == 4, "expected float32 XYZ")
    return a.shape, a.astype("<f4", copy=False).tobytes()


def metadata_copy(src, dst, extension):
    shutil.copytree(src, dst)
    path = dst / "meta.json"
    obj = read(path)
    if extension is None:
        del obj["uuid"]
    else:
        obj.update(extension)
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf8")


def identity(folder, namespace):
    key = read(folder / "meta.json").get("uuid", folder.name)
    try:
        return str(uuid.UUID(key))
    except ValueError:
        return str(uuid.uuid5(namespace, "patch:" + key)) if namespace else None


def trial(root, args, cases, source, name, folders, *, start=None, derive=False, bind=False):
    """Compare CLI totals, stored IDs, reference coordinates and re-exported arrays."""
    folder = root / name
    folder.mkdir()
    db = folder / "trial.vcobj"
    expected = {}
    if start:
        prior, expected = cases[start]
        shutil.copyfile(prior, db)
    flags = ["--db", str(db), "--author", "compatibility", "--no-progress"]
    if derive:
        flags += ["--derive-uuids", str(args.ns)]
    if bind:
        flags += ["--volume-uuid", args.volume, "--scale-factor", "1"]
    for item in folders:
        flags += ["--surface", str(item)]
    # Explicit folder order controls which mesh can survive a collision.
    incoming = {}
    for path in folders:
        uid = identity(path, args.ns if derive else None)
        if uid is not None:
            incoming.setdefault(uid, path.stem)
    added = len(incoming.keys() - expected.keys())
    problems = len(folders) - added
    expected = incoming | expected
    cp = subprocess.run([args.ingest, *flags], capture_output=True, text=True, errors="replace")
    totals = re.findall(r"^(\d+) ingested, (\d+) problems", cp.stdout, re.M)
    require(len(totals) == len(folders) and cp.returncode == int(problems > 0)
            and sum(int(n) for n, _ in totals) == added
            and sum(int(k) for _, k in totals) == problems, name + " failed: " + cp.stderr[-350:])
    wal = Path(str(db) + "-wal")
    require(db.is_file() and (not wal.exists() or not wal.stat().st_size), "store is still active")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as con:
        require(con.execute("PRAGMA user_version").fetchone() == (RELEASES[args.version],),
                "store schema does not match selected version")
        require(con.execute("PRAGMA quick_check").fetchall() == [("ok",)], "bad store")
        rows = con.execute("SELECT uuid,kind,name,meta,approval_state FROM objects").fetchall()
    require({str(uuid.UUID(bytes=r[0])): r[2] for r in rows} == expected and len(rows) == len(expected),
            "stored identities differ")
    cases[name] = db, expected
    grids = set()
    bound = marks = 0
    for key, kind, label, meta, state in rows:
        uid = str(uuid.UUID(bytes=key))
        require(kind == "surface" and state == "pending", "unexpected native record")
        out = folder / (uid + ".tifxyz")
        subprocess.run([args.export, "--db", str(db), "--uuid", uid, "--output", str(out)],
                       stdout=subprocess.DEVNULL, check=True)
        exported = read(out / "meta.json")
        require(exported["uuid"] == uid, "wrong export")
        original = source[label]
        require(exported["scale"] == read(original / "meta.json")["scale"], "changed grid sampling scale")
        xyz = geometry(out)
        require(xyz == geometry(original), "XYZ changed on export")
        grids.add((xyz[0], sha256(xyz[1]).digest()))
        coordinates = json.loads(meta)["coordinates"]
        frame = {"volume_uuid": args.volume, "scale_factor": 1}
        target = frame if bind or name == "explicit_metadata" else dict.fromkeys(frame)
        require(coordinates == exported["coordinates"] == target, "unexpected coordinate binding")
        bound += int(coordinates == frame)
        mark = out / "mark.tif"
        require(mark.exists() == (args.study == "mark" and not name.startswith("helper_no_mark")),
                "unexpected channel presence")
        if mark.exists():
            data = pixels(mark)
            np.testing.assert_array_equal(data, pixels(original / "mark.tif"), strict=True)
            require(sha256(data.tobytes()).hexdigest() == MARK, "changed quality classifications")
            marks += 1
    return dict(revision=args.version, schema=RELEASES[args.version], case=name, requested=len(folders),
                derive=int(derive), cli_frame=int(bind), exit=cp.returncode, added=added,
                problems=problems, surfaces=len(rows), unique_xyz=len(grids), exact_exports=len(rows),
                bound=bound, exact_marks=marks)


def study(args, tmp):
    helper = writer(args.helper, tmp)
    cases = {}
    if args.study == "841":
        manifest = read(ROOT / "source/frame841.json")
        args.volume = manifest["volume"]
        args.ns = uuid.UUID(manifest["namespace"])
        raw, keyed, absent, staged, prior = [], [], [], [], []
        for row in manifest["meshes"]:
            name = Path(row["root"]).name
            src = tmp / "mesh" / name
            copy_source(args.source / name, src, {k: v["sha256"] for k, v in row["files"].items()})
            raw.append(src)
            keyed.append(tmp / "folder" / name)
            absent.append(tmp / "deleted" / name)
            staged.append(tmp / "staged" / name)
            prior.append(tmp / "helper" / name)
            metadata_copy(src, keyed[-1], {"uuid": name})
            metadata_copy(src, absent[-1], None)
            helper(src, read(src / "meta.json"), prior[-1], {})
        require(len(raw) == 3 and raw[0].name == W00, "unexpected 841 inputs")
        cmd = [sys.executable, "-B", str(ROOT / "stage_tifxyz.py"), str(tmp / "mesh"),
               str(tmp / "staged"), "--namespace", str(args.ns)]
        subprocess.run(cmd, check=True)
        subprocess.run([*cmd, "--verify"], check=True)
        groups = [("raw_w00", raw[:1]), ("raw_three", raw), ("remove_key", absent), ("folder_key", keyed),
                  ("stage_w00", staged[:1]), ("stage_three", staged), ("helper_w00", prior[:1]), ("helper_three", prior)]
    else:
        args.volume = "20250728140407"
        args.ns = uuid.uuid5(uuid.NAMESPACE_URL,
            "https://github.com/AndreasHad04/pherc139-unrolled/tree/5a50e3dfe3fd573639f54eb86853d7fea7a5db87/turns")
        src = tmp / "turns" / TURN
        copy_source(args.source, src, FILES)
        raw = [src]
        marked = tmp / "selected" / (TURN + ".tifxyz")
        empty = tmp / "omitted" / (TURN + ".tifxyz")
        helper(src, read(src / "meta.json"), marked, {"mark": src / "mark.tif"})
        helper(src, read(src / "meta.json"), empty, {})
        require(identity(marked, None) == identity(empty, None), "different helper IDs")
        groups = [("raw_turn", raw), ("helper_with_mark", [marked]), ("helper_no_mark", [empty])]
        staged = [marked]
    source = {p.stem: p for p in raw}
    for name, folders in groups:
        yield trial(tmp, args, cases, source, name, folders)
    bound = []
    for path in staged:
        bound.append(tmp / "bound" / path.name)
        metadata_copy(path, bound[-1], {"coordinates": {"volume_uuid": args.volume, "scale_factor": 1}})
    yield trial(tmp, args, cases, source, "explicit_metadata", bound)
    if args.study == "841":
        for name in ("stage_three", "helper_three"):
            yield trial(tmp, args, cases, source, "stage_after_" + name, staged, start=name)
    if args.version == "54e1f07":
        for name, folders in groups:
            if name.startswith(("stage_", "helper_")) and name.endswith("w00"):
                continue
            yield trial(tmp, args, cases, source, name + "_flags", folders, derive=True, bind=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("study", choices=("841", "mark"))
    p.add_argument("source", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("--helper", type=Path, required=True, help="pinned local segment_ink.py")
    p.add_argument("--version", choices=RELEASES, required=True)
    a = p.parse_args()
    dest = a.report
    if not a.source.is_dir() or a.source.is_symlink():
        p.error("expected a local fixture directory")
    if (dest.suffix != ".csv" or dest.exists() or dest.is_symlink() or not dest.parent.is_dir()
            or dest.resolve().is_relative_to(a.source.resolve())
            or dest.resolve().is_relative_to(a.helper.resolve().parent)):
        p.error("use a new CSV outside both input trees, with an existing parent")
    a.ingest, a.export = (shutil.which("vc_object_" + k) for k in ("ingest", "export"))
    if not a.ingest or not a.export:
        p.error("both pinned native tools must be on PATH")
    help_text = subprocess.check_output([a.ingest, "--help"], text=True)
    require(("--derive-uuids" in help_text) == (a.version == "54e1f07"), "unexpected importer options")
    with TemporaryDirectory(prefix="mesh-compat-") as tmp:
        rows = list(study(a, Path(tmp).resolve()))
    with dest.open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "verified cases written to", dest)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError,
            KeyError, AssertionError) as error:
        raise SystemExit(f"Compatibility check stopped: {error}") from None
