"""Offline duplicate and mark controls on two small source pairs.

Run python -B benchmark/alias_controls.py PATH_TO_STAGE_TIFXYZ_PY PATH_TO_TRIAL_PAIRS NEW_REPORT.csv

Only the staging CLI entry point is invoked. The inputs contain no real marks.
All mark files, nested history records and coordinate changes below are tests.
No modified data leave the new temporary folder beside the report.
"""
import argparse
from contextlib import redirect_stdout, redirect_stderr
import csv
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import tempfile
from uuid import UUID, uuid5

import numpy as np
import tifffile


NS = {"PHerc0800": "9df96d60-2bc0-53f1-9d13-79f7edd54285",
      "PHerc0814": "2d091f8d-c29e-5343-9f68-54969e187171"}
IDS = ["b7bdee11-f054-5843-8836-2d4d76dbf19b", "9bc4e015-ec7e-44d6-b23f-46db98f0c261"]
FAKE_FRAME = "99990101000000"
OPT_IN = ["--placeholder", "out", "--allow-negative-xy"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root):
    return {p.relative_to(root): sha(p) for p in root.rglob("*") if p.is_file()}


def read_grid(folder):
    return np.stack([tifffile.imread(folder/(a+".tif"), maxworkers=1) for a in "xyz"], axis=-1)


def modify(folder, operation=None, uid=None, mark=None, nested=False, frame=None):
    meta = folder/"meta.json"
    d = json.loads(meta.read_bytes())
    if nested:
        # Deliberately put the nested keys first to catch an unanchored string replacement.
        d = {"history": [{"uuid": d["uuid"], "children": [{"uuid": "output_tifxyz"}]}], **d}
    if uid is not None:
        d["uuid"] = uid
    if frame is not None:
        d["volume"] = frame
    if uid is not None or frame is not None or nested:
        meta.write_bytes((json.dumps(d, indent=2)+"\n").encode())
    xyz = read_grid(folder)
    if operation == "rotate":
        xyz = np.rot90(xyz)
    elif operation == "reverse_pad":
        xyz = np.pad(xyz[::-1, :, :], ((1, 4), (3, 2), (0, 0)), constant_values=-1)
    elif operation == "translate":
        xyz[xyz[..., 2] > 0, 0] += 5.
    if operation:
        for i, a in enumerate("xyz"):
            tifffile.imwrite(folder/(a+".tif"), xyz[..., i], metadata=None)
    if mark is not None:
        j, i = np.indices(xyz.shape[:2])
        out = ((j+2*i+mark) % 4 + 1).astype("uint8")
        tifffile.imwrite(folder/"mark.tif", out, metadata=None)


def execute(cli, source, output, sample, flags, mode, error=None):
    args = [str(source)]
    if mode != "check":
        args.append(str(output))
    args += ["--namespace", NS[sample], *flags]
    if mode != "stage":
        args.append("--"+mode)
    log = io.StringIO()
    with redirect_stdout(log), redirect_stderr(log):
        try:
            status = cli.main(args) or 0
        except SystemExit as exc:
            status = exc.code
    msg = log.getvalue()
    if error is None and status != 0:
        raise RuntimeError(msg)
    if error is not None and (status != 1 or error not in msg):
        raise RuntimeError(f"Expected refusal {error}, got {status}: {msg}")


def run_case(cli, tmp, case, source, *, sample="PHerc0800", flags=(), error=None):
    dest = tmp/(case+"-output")
    before = snapshot(source)
    execute(cli, source, dest, sample, flags, "check", error)
    execute(cli, source, dest, sample, flags, "stage", error)
    result = dict(sample=sample, case=case, result="rejected" if error else "staged",
                  reason=error or "", checked_xyz_files=0, synthetic_marks=0,
                  preserved_uuids=0, derived_uuids=0, nested_histories=0,
                  tampering_detected=0)
    if error:
        if dest.exists():
            raise RuntimeError("Refusal left output")
    else:
        execute(cli, source, dest, sample, flags, "verify")
        report = json.loads((dest/"staging.json").read_bytes())
        assert len(report["surfaces"]) == len(list(source.iterdir()))
        for row in report["surfaces"]:
            name = row["folder"]
            orig, staged = source/name, dest/name
            raw = (orig/"meta.json").read_bytes()
            old = json.loads(raw)
            source_id = old["uuid"]
            if source_id in {"output_tifxyz", "out"}:
                desired = str(uuid5(UUID(NS[sample]),"patch:"+name))
                # Replace only the direct UUID by comparing the entire object.
                assert json.loads((staged/"meta.json").read_bytes()) == {**old, "uuid": desired}
                result["derived_uuids"] += 1
            else:
                desired = source_id
                assert (staged/"meta.json").read_bytes() == raw
                result["preserved_uuids"] += 1
            assert row["uuid"] == desired
            if "history" in old:
                assert old["history"] == json.loads((staged/"meta.json").read_bytes())["history"]
                result["nested_histories"] += 1
            for filename in ("x.tif", "y.tif", "z.tif", "mark.tif"):
                if (orig/filename).is_file():
                    assert sha(orig/filename) == sha(staged/filename) == row["files"][filename]
                    result["synthetic_marks" if filename == "mark.tif" else "checked_xyz_files"] += 1
        if result["synthetic_marks"]:
            mark = next(dest.glob("*.tifxyz/mark.tif"))
            intact = mark.read_bytes()
            damaged = bytearray(intact)
            damaged[-1] ^= 1
            mark.write_bytes(damaged)
            execute(cli, source, dest, sample, flags, "verify", "checksum changed")
            mark.write_bytes(intact)
            execute(cli, source, dest, sample, flags, "verify")
            result["tampering_detected"] = 1
    if snapshot(source) != before:
        raise ValueError("Staging modified the source")
    return result


def experiment(cli, fixtures, tmp):
    base = fixtures/"PHerc0800"/"original"
    p = sorted(base.iterdir())
    assert len(p) == 2
    yield run_case(cli, tmp, "original_pair", base)
    alias = fixtures/"alias"/"original"
    np.testing.assert_array_equal(read_grid(p[0]),read_grid(alias/"normalized-copy.tifxyz"))
    yield run_case(cli,tmp,"normalized_copy",alias,error="duplicate geometry")
    for case, action, ids, marked, expected in [
        ("rotate", "rotate", (None,None), False, "duplicate geometry"),
        ("reverse_repad", "reverse_pad", (None,None), False, "duplicate geometry"),
        ("same_existing_id", "rotate", (IDS[0],IDS[0]), False, "UUID collision"),
        ("different_existing_ids", "reverse_pad", IDS, False, "duplicate geometry"),
        ("different_marks", None, (None,None), True, "duplicate geometry"),
    ]:
        source=tmp/case
        for j,name in enumerate((p[0].name,"normalized-copy.tifxyz")):
            folder=shutil.copytree(p[0],source/name)
            modify(folder, operation=action if j else None, uid=ids[j], mark=j if marked else None)
        if marked:
            assert len({sha(f) for f in source.glob("*.tifxyz/mark.tif")}) == 2
        yield run_case(cli,tmp,case,source,error=expected)
    # Keep labels isolated. The two shifted fixtures have synthetic frame
    # hints, no real registration, and are never used to measure fit quality.
    for k,case in enumerate(("same_segment_new_frame","new_segment_new_frame","metadata_frame")):
        source=tmp/case
        shutil.copytree(p[0], source/p[0].name)
        other=p[0] if k==0 else p[1]
        name=other.name.replace("20250521135224",FAKE_FRAME) if k<2 else other.name
        copy=shutil.copytree(other,source/name)
        modify(copy,operation="translate",frame=FAKE_FRAME if k==2 else None)
        yield run_case(cli,tmp,case,source,error="repeated source segment" if k==0 else "different volume frames")
    # Negative control for the scope of exact matching. Omit both source
    # segment and volume hints. The translated alias is now undetectable.
    no_hint=tmp/"blind-change"
    shutil.copytree(p[0],no_hint/p[0].name)
    translated=shutil.copytree(p[0],no_hint/"translated.tifxyz")
    modify(translated,operation="translate")
    yield run_case(cli,tmp,"unhinted_translation_limit",no_hint)
    mixed=shutil.copytree(fixtures/"canonical"/"mixed",tmp/"mixed")
    for j,folder in enumerate(sorted(mixed.iterdir())):
        np.testing.assert_array_equal(read_grid(folder),read_grid(p[j]))
        modify(folder,mark=j,nested=True)
    yield run_case(cli,tmp,"mixed_ids_marks_nested",mixed)
    sample="PHerc0814"
    source=fixtures/sample/"original"
    # Two 'out' sources require review. Exactly one of these extends past XY.
    yield run_case(cli,tmp,"default_extra_key_refusal",source,sample=sample,error="UUID")
    yield run_case(cli,tmp,"negative_xy_refusal",source,sample=sample,
                   flags=OPT_IN[:2],error="negative x or y")
    approved=shutil.copytree(source,tmp/"reviewed814")
    for j,folder in enumerate(sorted(approved.iterdir())):
        modify(folder,mark=j,nested=True)
    yield run_case(cli,tmp,"reviewed_814_marks_nested",approved,sample=sample,flags=OPT_IN)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("cli","fixtures","out"):
        parser.add_argument(key,type=Path)
    a=parser.parse_args()
    if not __debug__:
        parser.error("normal Python assertions are required")
    if a.out.exists() or a.out.resolve().is_relative_to(a.fixtures.resolve()):
        parser.error("choose a new report outside the fixtures")
    spec=importlib.util.spec_from_file_location("stager",a.cli)
    cli=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    print("CLI SHA-256",sha(a.cli))
    with tempfile.TemporaryDirectory(dir=a.out.parent.resolve()) as scratch:
        rows=list(experiment(cli,a.fixtures.resolve(),Path(scratch)))
    with a.out.open("x",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("passed",len(rows),"expected outcomes")


if __name__=="__main__":
    main()
