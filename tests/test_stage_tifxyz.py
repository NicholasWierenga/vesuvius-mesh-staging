"""Offline CLI tests. Every surface, sidecar and identifier is synthetic."""

import hashlib
import importlib.util
import json
import os
import stat
import subprocess
import sys
import uuid
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import tifffile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "stage_tifxyz.py"
if not SCRIPT.is_file():
    SCRIPT = ROOT / "tool" / "stage_tifxyz.py"
NS = uuid.UUID("7b9f3aa1-0fe1-439a-80f2-c678ae02d33b")
SECOND = uuid.UUID("f245e028-aaa7-41f7-b5e1-05958c26e505")
GENUINE = "b38de093-1111-4542-9341-a81bea54a3bc"
PLACEHOLDER = "output_tifxyz"
SPEC = importlib.util.spec_from_file_location("staging_cli", SCRIPT)
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)


def invoke(source, target, namespace=NS, *flags):
    command = [str(source)]
    if target is not None:
        command.append(str(target))
    if namespace is not None:
        command.extend(["--namespace", str(namespace)])
    command.extend(flags)
    stream = StringIO()
    with redirect_stderr(stream), redirect_stdout(stream):
        try:
            status = CLI.main(command)
        except SystemExit as exc:
            status = exc.code
    return status or 0, stream.getvalue()


def snapshot(folder):
    """Include empty directories and link targets, without traversing links."""
    result = {}
    for item in folder.iterdir():
        if item.is_symlink():
            result[item.name] = ("link", os.readlink(item))
        elif item.is_dir():
            result[item.name] = snapshot(item)
        else:
            result[item.name] = item.read_bytes()
    return result


def mesh(root, name, pos=0, uid=PLACEHOLDER, rotate=0):
    directory = root / name
    directory.mkdir(parents=True)
    i, j = np.indices((5, 7), dtype=np.float32)
    for axis, values in zip("xyz", (500 + pos + 20 * j, 100 + 20 * i, 900 + i + j * j / 10)):
        tifffile.imwrite(
            directory / (axis + ".tif"),
            np.rot90(values, rotate).copy(),
            photometric="minisblack",
            metadata=None,
        )
    doc = {
        "uuid": uid,
        "type": "seg",
        "format": "tifxyz",
        "scale": [0.05, 0.05],
        "name": name,
        "provenance": {"note": "source café", "revision": 2, "uuid": GENUINE},
        "tags": ["synthetic"],
    }
    (directory / "meta.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return directory


def meta(surface):
    return json.loads((surface / "meta.json").read_bytes())


def derived(namespace, name):
    return str(uuid.uuid5(namespace, "patch:" + name))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def staged(source, target, namespace=NS):
    before = snapshot(source)
    code, message = invoke(source, target, namespace)
    assert code == 0, message
    assert before == snapshot(source), "the source changed during staging"
    manifest = json.loads((target / "staging.json").read_bytes())
    assert manifest["schema_version"] == 1
    assert manifest["namespace"] == str(namespace)
    assert [r["folder"] for r in manifest["surfaces"]] == sorted(p.name for p in source.iterdir())
    ids = {}
    for row in manifest["surfaces"]:
        src = source / row["folder"]
        dest = target / src.name
        assert dest.is_dir() and not dest.is_symlink()
        desired = meta(src)
        assert row["source_uuid"] == desired["uuid"]
        assert row["original_meta_sha256"] == sha(src / "meta.json")
        if desired["uuid"] == PLACEHOLDER:
            desired["uuid"] = derived(namespace, src.name)
            assert row["action"] == "derived"
        else:
            assert row["action"] == "preserved"
        assert row["uuid"] == desired["uuid"]
        assert meta(dest) == desired
        raw = (src / "meta.json").read_bytes()
        if row["action"] == "derived":
            raw = raw.replace(
                b'"uuid": "output_tifxyz"', b'"uuid": "' + row["uuid"].encode() + b'"'
            )
        assert (dest / "meta.json").read_bytes() == raw
        ids[src.name] = desired["uuid"]
        assert row["files"] == {part.name: sha(dest / part.name) for part in src.iterdir()}
        assert {item.name for item in dest.iterdir()} == {item.name for item in src.iterdir()}
        for part in src.iterdir():
            copy = dest / part.name
            assert copy.is_file() and not copy.is_symlink()
            assert not part.samefile(copy), "a hard-linked output can modify its source"
            if part.name != "meta.json":
                assert part.read_bytes() == copy.read_bytes()
    assert len(set(ids.values())) == len(ids)
    return ids


def refused(parent, source, target, namespace=NS):
    before = snapshot(parent)
    code, message = invoke(source, target, namespace)
    assert code != 0, message
    assert message.strip(), "refusal must give a diagnostic"
    assert snapshot(parent) == before, "staging left partial files or changed an existing path"


def test_mixed_batch_stability_and_exact_copies(tmp_path):
    source = tmp_path / "input with spaces"
    x = mesh(source, "a01.tifxyz", 0)
    mesh(source, "b02.tifxyz", 150)
    mesh(source, "g03.tifxyz", 300, GENUINE)
    tifffile.imwrite(x / "mask.tif", np.full((5, 7), 255, np.uint8), metadata=None)
    (x / "auxiliary.bin").write_bytes(b"\x00\x01\xff\x00aux\r\n")
    (x / "notes.json").write_text('{"uuid":"output_tifxyz"}\n', encoding="utf-8")
    first = staged(source, tmp_path / "first")
    assert first["g03.tifxyz"] == GENUINE
    assert first["a01.tifxyz"] != first["b02.tifxyz"]
    moved = tmp_path / "same names elsewhere"
    for name, pos, uid in [
        ("g03.tifxyz", 300, GENUINE),
        ("b02.tifxyz", 150, PLACEHOLDER),
        ("a01.tifxyz", 0, PLACEHOLDER),
    ]:
        mesh(moved, name, pos, uid)
    assert staged(moved, tmp_path / "second") == first
    changed = staged(source, tmp_path / "another namespace", SECOND)
    assert changed["g03.tifxyz"] == GENUINE
    assert changed["a01.tifxyz"] != first["a01.tifxyz"]
    assert changed["b02.tifxyz"] != first["b02.tifxyz"]


@pytest.mark.parametrize("other", [GENUINE, "derived-first", "derived-last"])
def test_duplicate_or_preexisting_derived_uuid(tmp_path, other):
    source = tmp_path / "src"
    if other == GENUINE:
        mesh(source, "a.tifxyz", 0, GENUINE)
        mesh(source, "z.tifxyz", 300, GENUINE)
    else:
        a, b = ("a.tifxyz", "z.tifxyz") if other == "derived-first" else ("z.tifxyz", "a.tifxyz")
        mesh(source, a)
        mesh(source, b, 300, derived(NS, a))
    refused(tmp_path, source, tmp_path / "out")


@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
@pytest.mark.parametrize("reflect", [False, True])
def test_same_geometry_under_distinct_names_or_rotation(tmp_path, rotation, reflect):
    source = tmp_path / "src"
    mesh(source, "a.tifxyz")
    other = mesh(source, "b.tifxyz", rotate=rotation)
    if reflect:
        for axis in "xyz":
            p = other / (axis + ".tif")
            tifffile.imwrite(p, tifffile.imread(p)[:, ::-1].copy(), metadata=None)
    refused(tmp_path, source, tmp_path / "out")


@pytest.mark.parametrize(
    "bad",
    [
        "absent",
        "invalid",
        "missing_id",
        "null",
        "unknown",
        "padded",
        "empty",
        "wrong_type",
        "missing_z",
    ],
)
def test_late_invalid_source_is_atomic(tmp_path, bad):
    source = tmp_path / "src"
    mesh(source, "a.tifxyz")
    late = mesh(source, "z.tifxyz", 300)
    path = late / "meta.json"
    if bad == "absent":
        path.unlink()
    elif bad == "invalid":
        path.write_bytes(b'{"uuid":')
    elif bad == "missing_z":
        (late / "z.tif").unlink()
    else:
        doc = meta(late)
        if bad == "missing_id":
            del doc["uuid"]
        else:
            doc["uuid"] = {
                "null": None,
                "unknown": "other_placeholder",
                "padded": " output_tifxyz ",
                "empty": "",
                "wrong_type": 1,
            }[bad]
        path.write_text(json.dumps(doc), encoding="utf-8")
    refused(tmp_path, source, tmp_path / "out")


@pytest.mark.parametrize("choice", ["empty", "existing", "file", "same", "nested", "subfolder"])
def test_refuse_existing_or_recursive_destination(tmp_path, choice):
    src = tmp_path / "src"
    surface = mesh(src, "q.tifxyz")
    dest = tmp_path / "out"
    if choice == "empty":
        dest.mkdir()
    elif choice == "existing":
        dest.mkdir()
        (dest / "do-not-touch").write_bytes(b"existing")
    elif choice == "file":
        dest.write_bytes(b"existing")
    elif choice == "same":
        dest = src
    elif choice == "nested":
        dest = src / "nested" / "out"
    elif choice == "subfolder":
        dest = surface / "out"
    refused(tmp_path, src, dest)


@pytest.mark.parametrize("namespace", [None, "not-a-uuid"])
def test_no_implicit_namespace(tmp_path, namespace):
    src = tmp_path / "src"
    mesh(src, "q.tifxyz")
    refused(tmp_path, src, tmp_path / "out", namespace)


def test_canonical_only_batch(tmp_path):
    src = tmp_path / "src"
    mesh(src, "canonical.tifxyz", uid=GENUINE)
    assert staged(src, tmp_path / "out") == {"canonical.tifxyz": GENUINE}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("type", "volume"),
        ("format", "obj"),
        ("scale", None),
        ("scale", [0.1]),
        ("scale", [1, 2, 3]),
        ("scale", [0, 0.05]),
        ("scale", [-0.05, 0.05]),
        ("scale", [True, 0.05]),
        ("scale", [0.05, float("inf")]),
        ("scale", [0.05, float("nan")]),
        ("uuid", GENUINE.upper()),
        ("uuid", str(uuid.UUID(int=0))),
        ("uuid", "b38de093-1111-4542-0341-a81bea54a3bc"),
    ],
)
def test_invalid_surface_contract(tmp_path, key, value):
    source = tmp_path / "src"
    surface = mesh(source, "a.tifxyz")
    doc = meta(surface)
    doc[key] = value
    (surface / "meta.json").write_text(json.dumps(doc), encoding="utf8")
    refused(tmp_path, source, tmp_path / "out")


@pytest.mark.parametrize("field", ["type", "format", "scale"])
def test_missing_required_metadata(tmp_path, field):
    src = tmp_path / "src"
    path = mesh(src, "a.tifxyz")
    doc = meta(path)
    del doc[field]
    (path / "meta.json").write_text(json.dumps(doc), encoding="utf8")
    refused(tmp_path, src, tmp_path / "out")


def test_duplicate_xyz_ignores_lattice_order_and_invalid_padding(tmp_path):
    src = tmp_path / "src"
    original = mesh(src, "a.tifxyz")
    other = mesh(src, "b.tifxyz", uid=GENUINE)
    for axis in "xyz":
        name = axis + ".tif"
        values = tifffile.imread(original / name)
        rearranged = np.roll(values.ravel(), 5).reshape(values.shape)
        padded = np.pad(rearranged, 1, constant_values=-1)
        tifffile.imwrite(other / name, padded, metadata=None)
    refused(tmp_path, src, tmp_path / "out")


def test_equal_axis_histograms_do_not_make_duplicate_triples(tmp_path):
    src = tmp_path / "src"
    mesh(src, "a.tifxyz")
    second = mesh(src, "b.tifxyz")
    path = second / "z.tif"
    values = tifffile.imread(path)
    tifffile.imwrite(path, np.roll(values, 1, axis=0), metadata=None)
    assert len(staged(src, tmp_path / "out")) == 2


@pytest.mark.parametrize("delta", [-1.0, -2.0, float("nan"), float("inf")])
def test_invalid_or_partly_missing_xyz(tmp_path, delta):
    src = tmp_path / "src"
    surface = mesh(src, "a.tifxyz")
    path = surface / "y.tif"
    values = tifffile.imread(path)
    values[0, 0] = delta
    tifffile.imwrite(path, values, metadata=None)
    refused(tmp_path, src, tmp_path / "out")


@pytest.mark.parametrize("malformed", ["uint16", "wrong_shape", "no_valid_quad", "not_tiff"])
def test_malformed_geometry(tmp_path, malformed):
    src = tmp_path / "src"
    surface = mesh(src, "a.tifxyz")
    path = surface / "z.tif"
    values = tifffile.imread(path)
    if malformed == "uint16":
        tifffile.imwrite(path, values.astype("uint16"), metadata=None)
    elif malformed == "wrong_shape":
        tifffile.imwrite(path, values[:-1], metadata=None)
    elif malformed == "no_valid_quad":
        for axis in "xyz":
            tifffile.imwrite(surface / (axis + ".tif"), np.full_like(values, -1), metadata=None)
    else:
        path.write_bytes(b"corrupted")
    refused(tmp_path, src, tmp_path / "out")


def test_nonlowercase_surface_extension(tmp_path):
    src = tmp_path / "src"
    mesh(src, "a.TIFXYZ")
    refused(tmp_path, src, tmp_path / "out")


def test_nonrecursive_input_root(tmp_path):
    src = tmp_path / "src"
    mesh(src / "deep", "a.tifxyz")
    refused(tmp_path, src, tmp_path / "out")


@pytest.mark.parametrize("link", ["surface", "geometry", "metadata", "sidecar", "cycle", "broken"])
def test_reject_linked_inputs(tmp_path, link):
    source = tmp_path / "src"
    surface = mesh(source, "a.tifxyz")
    external = mesh(tmp_path / "outside", "b.tifxyz", 300)
    if link == "surface":
        path, target, directory = source / "b.tifxyz", external, True
    elif link == "cycle":
        path, target, directory = surface / "back", source, True
    else:
        name = {
            "geometry": "x.tif",
            "metadata": "meta.json",
            "sidecar": "note.bin",
            "broken": "missing.bin",
        }[link]
        path, target, directory = surface / name, external / name, False
        if path.exists():
            path.unlink()
        if link == "sidecar":
            target.write_bytes(b"outside")
    try:
        path.symlink_to(target, target_is_directory=directory)
    except (NotImplementedError, OSError) as e:
        pytest.skip(f"symlink creation unavailable: {e}")
    refused(tmp_path, source, tmp_path / "out")


def test_check_cli_does_not_create_an_output(tmp_path):
    src = tmp_path / "src"
    mesh(src, "ok.tifxyz")
    mesh(src, "keep.tifxyz", 300, GENUINE)
    saved = snapshot(tmp_path)
    env = dict(
        os.environ,
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    result = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), str(src), "--check", "--namespace", str(NS)],
        env=env,
        check=False,
        cwd=tmp_path,
        capture_output=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
    assert b"Checked 2 surfaces" in result.stdout
    assert saved == snapshot(tmp_path)
    assert invoke(src, tmp_path / "out", NS, "--check")[0] != 0
    assert invoke(src, None, NS, "--verify")[0] != 0
    assert invoke(src, None, NS, "--verify", "--check")[0] != 0
    assert saved == snapshot(tmp_path)


def test_check_rejects_duplicate_without_output(tmp_path):
    src = tmp_path / "src"
    mesh(src, "original.tifxyz")
    mesh(src, "copy.tifxyz", rotate=1)
    saved = snapshot(tmp_path)
    status, msg = invoke(src, None, NS, "--check")
    assert status != 0 and "duplicate" in msg.lower()
    assert saved == snapshot(tmp_path)


def test_check_and_verify_leave_original_and_staged_trees_unchanged(tmp_path):
    src = tmp_path / "src"
    mesh(src, "a.tifxyz")
    dest = tmp_path / "staged"
    staged(src, dest)
    saved = snapshot(tmp_path)
    assert invoke(src, dest, NS, "--verify")[0] == 0
    assert invoke(src, dest, SECOND, "--verify")[0] != 0
    assert snapshot(tmp_path) == saved


@pytest.mark.parametrize(
    "edit", ["manifest", "source", "metadata", "geometry", "sidecar", "removed", "added", "folder"]
)
def test_verify_detects_modifications_and_never_repairs(tmp_path, edit):
    src = tmp_path / "src"
    surface = mesh(src, "a.tifxyz")
    (surface / "info.txt").write_bytes(b"standalone auxiliary")
    dest = tmp_path / "staged"
    staged(src, dest)
    target = dest / surface.name
    if edit == "manifest":
        (dest / "staging.json").write_text("{}", encoding="utf8")
    elif edit == "source":
        (surface / "info.txt").write_bytes(b"new")
    elif edit == "metadata":
        (target / "meta.json").write_bytes((target / "meta.json").read_bytes() + b"\n")
    elif edit == "geometry":
        (target / "x.tif").write_bytes((target / "y.tif").read_bytes())
    elif edit == "sidecar":
        (target / "info.txt").write_bytes(b"new")
    elif edit == "removed":
        (target / "z.tif").unlink()
    elif edit == "added":
        (target / "additional").write_bytes(b"new")
    else:
        (dest / "unexpected").mkdir()
    saved = snapshot(tmp_path)
    code, msg = invoke(src, dest, NS, "--verify")
    assert code != 0 and msg.strip()
    assert snapshot(tmp_path) == saved


def test_copy_exception_cleans_partial_publication(tmp_path, monkeypatch):
    source = tmp_path / "src"
    mesh(source, "first.tifxyz")
    mesh(source, "second.tifxyz", 300)
    copy = CLI.shutil.copyfileobj
    n = 0

    def interrupt(reader, writer, **kwargs):
        nonlocal n
        n += 1
        if n == 4:
            writer.write(b"partial")
            raise OSError("simulated interruption")
        return copy(reader, writer, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(CLI.shutil, "copyfileobj", interrupt)
        refused(tmp_path, source, tmp_path / "out")
    assert n == 4


@pytest.mark.parametrize("ambiguity", ["uuid_derivation", "duplicate_uuid_key"])
def test_ambiguous_metadata(tmp_path, ambiguity):
    src = tmp_path / "src"
    surface = mesh(src, "a.tifxyz")
    doc = meta(surface)
    if ambiguity == "uuid_derivation":
        doc["uuid_derivation"] = {"namespace": str(SECOND), "name": "patch:previous.tifxyz"}
    raw = json.dumps(doc)
    if ambiguity == "duplicate_uuid_key":
        raw = '{"uuid":"' + GENUINE + '",' + raw[1:]
    (surface / "meta.json").write_text(raw, encoding="utf8")
    refused(tmp_path, src, tmp_path / "out")


def test_only_top_level_uuid_changes_with_nested_placeholder(tmp_path):
    src = tmp_path / "src"
    surface = mesh(src, "a.tifxyz")
    dest = tmp_path / "out"
    raw = (
        b'{\n  "provenance": {"uuid":"output_tifxyz"}, "scale": [2.00e-2, 0.025],\n'
        b'  "type":"seg", "format":"tifxyz", "uuid" : "output_tifxyz",\n'
        b'  "extra":[{"uuid":"output_tifxyz"}]\n}\n'
    )
    (surface / "meta.json").write_bytes(raw)
    s, msg = invoke(src, dest)
    assert s == 0, msg
    expected = raw.replace(
        b'"uuid" : "output_tifxyz"', b'"uuid" : "' + derived(NS, surface.name).encode() + b'"'
    )
    assert (dest / surface.name / "meta.json").read_bytes() == expected
    assert (surface / "meta.json").read_bytes() == raw
    assert invoke(src, dest, NS, "--verify")[0] == 0


def test_orientation_tag_requires_unrotated_grid(tmp_path):
    src = tmp_path / "src"
    surface = mesh(src, "a.tifxyz")
    layer = surface / "y.tif"
    tifffile.imwrite(
        layer, tifffile.imread(layer), metadata=None, extratags=[(274, 3, 1, 6, False)]
    )
    refused(tmp_path, src, tmp_path / "out")


@pytest.mark.parametrize("file", ["x.tif", "meta.json", "staging.json"])
def test_verify_rejects_content_identical_hardlink(tmp_path, file):
    source = tmp_path / "src"
    surface = mesh(source, "a.tifxyz", uid=GENUINE)
    dest = tmp_path / "staged"
    staged(source, dest)
    if file == "staging.json":
        target = dest / file
        original = tmp_path / "copy.json"
        original.write_bytes(target.read_bytes())
    else:
        original = surface / file
        target = dest / surface.name / file
    target.unlink()
    try:
        target.hardlink_to(original)
    except OSError as err:
        pytest.skip(f"hard links unavailable: {err}")
    assert original.samefile(target)
    saved = snapshot(tmp_path)
    code, msg = invoke(source, dest, NS, "--verify")
    assert code != 0 and msg.strip()
    assert snapshot(tmp_path) == saved
    assert original.samefile(target)


@pytest.mark.parametrize("link_type", ["symlink", "reparse"])
def test_link_mode_detection_without_symlink_privileges(link_type):
    # Independent of the OS integration tests. Windows reparse points can
    # advertise a regular directory, so the attribute must also be honored.
    info = SimpleNamespace(
        st_mode=stat.S_IFLNK if link_type == "symlink" else stat.S_IFDIR,
        st_file_attributes=0 if link_type == "symlink" else stat.FILE_ATTRIBUTE_REPARSE_POINT,
    )
    path = SimpleNamespace(lstat=lambda: info)
    with pytest.raises(ValueError):
        CLI.check_kind(path)
