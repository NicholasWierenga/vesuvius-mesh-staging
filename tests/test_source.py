"""Synthetic, offline tests of the example mesh downloader and verifier."""

from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "source" / "fetch_meshes139.py"
SPEC = importlib.util.spec_from_file_location("fetch_meshes139", SCRIPT)
fetcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetcher)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("unexpected network request")

    monkeypatch.setattr(fetcher.http.client.HTTPSConnection, "request", reject)


def pin(monkeypatch, doc):
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    monkeypatch.setattr(fetcher, "PIN", sha256(raw).hexdigest())
    fetcher.MANIFEST.write_text(json.dumps(doc, indent=1), encoding="utf8")


@pytest.fixture
def manifest(tmp_path, monkeypatch):
    """A replacement manifest and tiny opaque bytes, never real mesh coordinates."""
    monkeypatch.setattr(fetcher, "MANIFEST", tmp_path / "fixture.json")
    doc = {"volume": "20250728140407", "meshes": {}}
    data = {}
    for i in range(37):
        folder = f"{i:014d}-on-20250728140407-9.362um-t2.tifxyz"
        stem = f"/PHerc0139/segments/{i:014d}-w{i:03d}_00000000/mesh/{folder}/"
        files = doc["meshes"][folder] = {}
        for name in ("meta.json", "x.tif", "y.tif", "z.tif"):
            body = (json.dumps({"format": "tifxyz", "uuid": "output_tifxyz", "i": i}).encode()
                    if name == "meta.json" else f"test-{i}-{name}".encode())
            digest = sha256(body).hexdigest()
            files[name] = {"url": "https://" + fetcher.HOST + stem + name,
                           "bytes": len(body), "sha256": digest}
            data[digest] = body
    pin(monkeypatch, doc)
    return doc, data


@pytest.fixture
def cache(tmp_path, manifest):
    path = tmp_path / "cache"
    path.mkdir()
    for key, body in manifest[1].items():
        (path / key).write_bytes(body)
    return path


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *map(str, args)])
    fetcher.main()


def test_offline_cache_to_verify_only(tmp_path, manifest, cache, monkeypatch, capsys):
    images, data = manifest
    out = tmp_path / "originals"
    run(monkeypatch, out, "--cache", cache)
    assert "148 cached files" in capsys.readouterr().out
    assert {p.name for p in out.iterdir()} == set(images["meshes"])
    for folder, records in images["meshes"].items():
        for name, record in records.items():
            target = out / folder / name
            assert target.read_bytes() == data[record["sha256"]]
            assert not target.samefile(cache / record["sha256"])
    run(monkeypatch, out, "--verify-only")
    expected_bytes = sum(len(obj) for obj in data.values())
    assert f"Verified 37 original meshes, 148 files, {expected_bytes:,} bytes." in capsys.readouterr().out
    for extra in (["--fetch"], ["--cache", cache]):
        with pytest.raises(SystemExit) as exc:
            run(monkeypatch, out, "--verify-only", *extra)
        assert exc.value.code == 2
    assert {p.name: p.read_bytes() for p in cache.iterdir()} == data


def test_missing_cache_is_offline_and_leaves_no_partial_tree(tmp_path, manifest, cache):
    meshes = fetcher.read_manifest()
    (cache / next(reversed(manifest[1]))).unlink()
    out = tmp_path / "target"
    with pytest.raises(FileNotFoundError, match="missing"):
        fetcher.materialize(out, meshes, cache=cache)
    assert not out.exists()
    assert not list(tmp_path.glob(".mesh139-*"))


@pytest.mark.parametrize("stale", ["wrong-size", "same-size"])
def test_occupied_bad_cache_entry_is_never_repaired(tmp_path, manifest, cache, stale):
    key = next(iter(manifest[1]))
    body = (cache / key).read_bytes()
    wrong = body[:-1] if stale == "wrong-size" else body[:-1] + b"!"
    (cache / key).write_bytes(wrong)
    out = tmp_path / "target"
    with pytest.raises(ValueError, match="size|SHA-256"):
        fetcher.materialize(out, fetcher.read_manifest(), cache, fetch=True)
    assert not out.exists()
    assert (cache / key).read_bytes() == wrong


def test_verify_only_detects_alterations_without_repair(tmp_path, cache, monkeypatch, capsys):
    out = tmp_path / "originals"
    run(monkeypatch, out, "--cache", cache)
    folder = next(out.iterdir())
    stale = folder / "unexpected.txt"
    stale.write_bytes(b"extra")
    with pytest.raises(SystemExit) as exc:
        run(monkeypatch, out, "--verify-only")
    assert exc.value.code == 2 and "unexpected file set" in capsys.readouterr().err
    stale.unlink()
    image = folder / "z.tif"
    corrupt = image.read_bytes()[:-1] + b"!"
    image.write_bytes(corrupt)
    with pytest.raises(SystemExit) as exc:
        run(monkeypatch, out, "--verify-only")
    assert exc.value.code == 2 and "SHA-256 mismatch" in capsys.readouterr().err
    assert image.read_bytes() == corrupt


def test_pin_and_duplicate_json_keys(manifest):
    fetcher.MANIFEST.write_text('{"volume": "edited"}', encoding="utf8")
    with pytest.raises(ValueError, match="unrecognized"):
        fetcher.read_manifest()
    fetcher.MANIFEST.write_text('{"volume": 1, "volume": 2}', encoding="utf8")
    with pytest.raises(ValueError, match="duplicate JSON key"):
        fetcher.read_manifest()


@pytest.mark.parametrize("mutation", ["directory", "cache_key", "source_path", "other_host", "byte_count"])
def test_unsafe_inputs_even_if_a_manifest_is_repinned(manifest, monkeypatch, mutation):
    doc, _ = manifest
    meshes = doc["meshes"]
    folder = next(iter(meshes))
    record = meshes[folder]["meta.json"]
    if mutation == "directory":
        meshes["../escape"] = meshes.pop(folder)
    elif mutation == "cache_key":
        record["sha256"] = "../escape"
    elif mutation == "byte_count":
        record["bytes"] = -1
    elif mutation == "source_path":
        record["url"] = record["url"].replace("/segments/", "/segments/../")
    else:
        record["url"] = record["url"].replace(fetcher.HOST, "example.invalid")
    pin(monkeypatch, doc)
    with pytest.raises(ValueError):
        fetcher.read_manifest()


def test_no_overwrite_even_if_destination_appears_late(tmp_path, manifest, cache, monkeypatch):
    dest = tmp_path / "target"
    verify = fetcher.verify

    def concurrent_writer(root, meshes):
        verify(root, meshes)
        dest.mkdir()
        (dest / "other").write_bytes(b"unrelated")

    monkeypatch.setattr(fetcher, "verify", concurrent_writer)
    meshes = fetcher.read_manifest()
    with pytest.raises(FileExistsError, match="appeared"):
        fetcher.materialize(dest, meshes, cache)
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        fetcher.materialize(dest, meshes, cache)
    assert {p.name: p.read_bytes() for p in dest.iterdir()} == {"other": b"unrelated"}
    assert not list(tmp_path.glob(".mesh139-*"))


def test_verify_rejects_a_reported_link_on_any_platform(tmp_path, cache, monkeypatch):
    # A portable check of the refusal branch even when a host forbids creating links.
    out = tmp_path / "copy"
    meshes = fetcher.read_manifest()
    fetcher.materialize(out, meshes, cache)
    linked = next(out.glob("*/x.tif"))
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda p: p == linked or original(p))
    with pytest.raises(ValueError, match="linked"):
        fetcher.verify(out, meshes)


def test_refuse_linked_file_and_dangling_destination(tmp_path, cache):
    root = tmp_path / "verified"
    meshes = fetcher.read_manifest()
    fetcher.materialize(root, meshes, cache)
    file = next(root.glob("*/x.tif"))
    target = tmp_path / "target"
    file.rename(target)
    dangling = tmp_path / "dangling"
    try:
        file.symlink_to(target)
        dangling.symlink_to(tmp_path / "missing", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks is not permitted here")
    with pytest.raises(ValueError, match="linked"):
        fetcher.verify(root, meshes)
    with pytest.raises(FileExistsError):
        fetcher.materialize(dangling, meshes, cache)


def test_fetch_only_missing_object_on_one_mocked_connection(tmp_path, manifest, cache, monkeypatch):
    doc, data = manifest
    record = next(iter(doc["meshes"].values()))["meta.json"]
    key = record["sha256"]
    (cache / key).unlink()
    events = []

    class Reply(io.BytesIO):
        status = 200

    class FixtureConnection:
        def __init__(self, host, timeout):
            assert host == fetcher.HOST and timeout > 0
            events.append("open")

        def request(self, method, target):
            assert method == "GET" and "https://" + fetcher.HOST + target == record["url"]
            events.append("request")

        def getresponse(self):
            return Reply(data[key])

        def close(self):
            events.append("close")

    monkeypatch.setattr(fetcher.http.client, "HTTPSConnection", FixtureConnection)
    dest = tmp_path / "out"
    assert fetcher.materialize(dest, fetcher.read_manifest(), cache, fetch=True) == 147
    assert events == ["open", "request", "close"]
    assert not (cache / key).exists()
    fetcher.verify(dest, fetcher.read_manifest())


@pytest.mark.parametrize("variant", ["inside", "through_parent", "same"])
def test_cache_is_never_a_destination(tmp_path, cache, manifest, variant):
    out = {"inside": cache / "nested" / "out",
           "through_parent": tmp_path / "missing" / ".." / "cache" / "out",
           "same": cache}[variant]
    with pytest.raises((ValueError, FileExistsError)):
        fetcher.materialize(out, fetcher.read_manifest(), cache, fetch=True)
    assert {p.name: p.read_bytes() for p in cache.iterdir()} == manifest[1]
    assert not (tmp_path / "missing").exists()


def test_partial_failure_leaves_missing_ancestors_absent(tmp_path, cache, manifest):
    (cache / next(reversed(manifest[1]))).unlink()
    with pytest.raises(FileNotFoundError, match="missing"):
        fetcher.materialize(tmp_path / "missing" / "nested" / "out",
                            fetcher.read_manifest(), cache)
    assert not (tmp_path / "missing").exists()
    assert not list(tmp_path.glob(".mesh139-*"))


@pytest.mark.parametrize("part", ["cache", "cache_entry", "output", "masked_by_dotdot"])
def test_refuse_link_or_reparse_before_publication(tmp_path, manifest, cache, monkeypatch, part):
    from types import SimpleNamespace
    import stat

    external = tmp_path / "external"
    external.mkdir()
    linked = {"cache": cache, "cache_entry": cache / next(iter(manifest[1])),
              "output": external, "masked_by_dotdot": external}[part]
    dest = external / "child" / "dest"
    if part == "masked_by_dotdot":
        dest = external / ".." / "dest"
    previous = Path.lstat

    def lstat(path):
        result = previous(path)
        if path == linked:
            return SimpleNamespace(st_mode=result.st_mode,
                                   st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return result

    monkeypatch.setattr(Path, "lstat", lstat)
    with pytest.raises(ValueError, match="link|reparse"):
        fetcher.materialize(dest, fetcher.read_manifest(), cache, fetch=True)
    assert {p.name: p.read_bytes() for p in cache.iterdir()} == manifest[1]
    assert not list(external.iterdir())
    assert not (tmp_path / "dest").exists()


def test_conventional_parent_relative_directories(tmp_path, cache, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    out = Path("../new/parents/originals")
    run(monkeypatch, out, "--cache", "../cache")
    run(monkeypatch, out, "--verify-only")
    assert len(list(out.glob("*/meta.json"))) == 37


def test_refuse_output_below_directory_link_to_cache(tmp_path, cache, manifest):
    link = tmp_path / "alias"
    try:
        link.symlink_to(cache, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks is not permitted here")
    with pytest.raises(ValueError, match="link|reparse"):
        fetcher.materialize(link / "nested" / "originals", fetcher.read_manifest(), cache)
    assert {p.name: p.read_bytes() for p in cache.iterdir()} == manifest[1]


def test_bad_last_download_cannot_publish_or_change_cache(tmp_path, manifest, cache, monkeypatch):
    key = next(reversed(manifest[1]))
    (cache / key).unlink()
    before = {p.name: p.read_bytes() for p in cache.iterdir()}
    events = []

    class Reply(io.BytesIO):
        status = 200

    class BrokenConnection:
        def __init__(self, host, timeout):
            assert host == fetcher.HOST

        def request(self, method, target):
            assert method == "GET"
            events.append(target)

        def getresponse(self):
            body = manifest[1][key]
            return Reply(body[:-1] + b"!")

        def close(self):
            pass

    monkeypatch.setattr(fetcher.http.client, "HTTPSConnection", BrokenConnection)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        fetcher.materialize(tmp_path / "new" / "tree" / "originals",
                            fetcher.read_manifest(), cache, fetch=True)
    assert len(events) == 1 and events[0].endswith("/z.tif")
    assert not (tmp_path / "new").exists()
    assert not list(tmp_path.glob(".mesh139-*"))
    assert {p.name: p.read_bytes() for p in cache.iterdir()} == before


def test_existing_cache_alias_is_refused_before_writing(tmp_path, manifest, cache, monkeypatch):
    alias = tmp_path / "second-name"
    alias.mkdir()
    samefile = Path.samefile

    def directory_alias(path, other):
        return (path == alias and other == cache) or samefile(path, other)

    monkeypatch.setattr(Path, "samefile", directory_alias)
    with pytest.raises(ValueError, match="read-only"):
        fetcher.materialize(alias / "new" / "out", fetcher.read_manifest(), cache)
    assert not list(alias.iterdir())
    assert {p.name: p.read_bytes() for p in cache.iterdir()} == manifest[1]
