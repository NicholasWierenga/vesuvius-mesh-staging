"""Offline w00 receipt rejection tests. No native command, image or store."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest

from ink_owner import channel_checks, contract


MESH = ("mesh", "20260220213127-on-20250821151531-9.366um.tifxyz",
        "f60c5fdf-4d87-5df2-ab3f-7f71b40ce342")
SHORT = ("PHerc0841_w00", "20260220213127-w00", "31d4619f-0769-54cd-bd5d-712dc055b195")
NAMES = ("ink_ink9um_s43", "ink_reader_v3")


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def header(profile=MESH, names=NAMES):
    parent, source, owner = profile
    channels = {name: dict(dtype="|u1", shape=[4220, 4760], sha256=digest("decoded-" + name))
                for name in names}
    files = dict(channel_checks.XYZ_SHA256)
    files["meta.json"] = digest("metadata")
    files.update({name + ".tif": digest("container-" + name) for name in names})
    return dict(version=1, owner=owner, parent=parent, source=source, volume="20250821151531",
                channel_order=list(names), channels=channels, files=files)


def reject(doc):
    original = deepcopy(doc)
    with pytest.raises(ValueError):
        contract.check_receipt(doc)
    assert doc == original


@pytest.mark.parametrize("profile", [MESH, SHORT])
@pytest.mark.parametrize("names", [("ink",), NAMES])
def test_approved_receipt_headers_only(profile, names):
    # A valid header authorizes no pixels without independent file checks.
    doc = header(profile, names)
    original = deepcopy(doc)
    accepted = contract.check_receipt(doc)
    assert list(accepted[doc["owner"]].items()) == [
        (name, doc["channels"][name]["sha256"]) for name in names
    ]
    assert doc == original


@pytest.mark.parametrize("field,value", [
    ("version", True), ("version", 2),
    ("owner", SHORT[2]), ("owner", MESH[2].upper()),
    ("owner", "8f6f1eef-fdf0-5bba-9b20-4f5230fd9783"),
    ("parent", SHORT[0]), ("parent", "other"), ("parent", "../mesh"),
    ("source", SHORT[1]), ("source", MESH[1] + "-store"),
    ("source", "other.tifxyz"), ("source", "../" + MESH[1]),
    ("volume", "20400101000000"), ("volume", 20250821151531),
    ("volume", "20250821151531-w00"), ("title", "unregistered-title"),
])
def test_owner_provenance_and_frame_are_bound(field, value):
    doc = header()
    doc[field] = value
    reject(doc)


@pytest.mark.parametrize("field,value", [
    ("shape", [4760, 4220]), ("shape", [211, 238]),
    ("shape", [4220, 4760, 1]), ("shape", [4220., 4760]),
    ("dtype", "uint8"), ("dtype", "<u1"), ("dtype", "|i1"),
    ("sha256", "f" * 63), ("sha256", "A" * 64), ("extra", "unexpected"),
])
def test_channel_header_is_exact(field, value):
    doc = header()
    doc["channels"][NAMES[1]][field] = value
    reject(doc)


@pytest.mark.parametrize("names", [
    (), ("ink", *NAMES), ("ink", "ink"), ("ink", "Ink"),
    ("ink_",), ("mark",), ("valid",), ("x",), ("ink_other.tif",),
    ("ink_../bad",), ("ink_\\bad",), ("ink_\u200breader",),
])
def test_channel_name_and_count_allowlist(names):
    reject(header(names=names))


@pytest.mark.parametrize("edit", [
    "repeated_order", "missing_from_order", "unknown_in_order", "same_decoded", "same_files",
    "wrong_grid_pin", "swapped_axes", "missing_meta", "extra_file", "alias_extension",
    "case_alias", "missing_channel", "bad_file_digest",
])
def test_names_and_fingerprints_are_not_a_bag(edit):
    doc = header()
    a, b = NAMES
    files = doc["files"]
    if edit == "repeated_order":
        doc["channel_order"] = [a, a]
    elif edit == "missing_from_order":
        doc["channel_order"] = [a]
    elif edit == "unknown_in_order":
        doc["channel_order"] = [a, "ink_unknown"]
    elif edit == "same_decoded":
        doc["channels"][b]["sha256"] = doc["channels"][a]["sha256"]
    elif edit == "same_files":
        files[b + ".tif"] = files[a + ".tif"]
    elif edit == "wrong_grid_pin":
        files["x.tif"] = digest("different-grid")
    elif edit == "swapped_axes":
        files["x.tif"], files["y.tif"] = files["y.tif"], files["x.tif"]
    elif edit == "missing_meta":
        del files["meta.json"]
    elif edit == "extra_file":
        files["mark.tif"] = digest("mark")
    elif edit == "alias_extension":
        files[a + ".tiff"] = files.pop(a + ".tif")
    elif edit == "case_alias":
        files[a.upper() + ".tif"] = digest("alias")
    elif edit == "missing_channel":
        del files[b + ".tif"]
    elif edit == "bad_file_digest":
        files[b + ".tif"] = "x" * 64
    reject(doc)


@pytest.mark.parametrize("profile,folder", [
    (MESH, SHORT[1] + "-store"), (SHORT, MESH[1]), (SHORT, SHORT[1]), (MESH, "other"),
])
def test_refuse_wrong_helper_title_before_hashing(monkeypatch, profile, folder):
    monkeypatch.setattr(contract.stage, "checked_path", lambda root: root)
    monkeypatch.setattr(contract, "hashes", lambda root: pytest.fail("read wrong folder"))
    with pytest.raises(ValueError, match="folder"):
        contract.validate(Path(folder), header(profile))


def test_exchanged_channel_pins_fail_even_with_matching_file_roster(monkeypatch):
    # Stub only the filesystem and decoder. Exercise the real name-to-hash check
    # with distinct, tiny byte strings in place of real decoded planes.
    root = Path(MESH[1])
    doc = header()
    monkeypatch.setattr(contract.stage, "checked_path", lambda path: path)
    monkeypatch.setattr(contract, "hashes", lambda path: dict(doc["files"]))
    monkeypatch.setattr(channel_checks, "_meta", lambda *args: {"scale": [0.05, 0.05]})

    def decode(path, shape, dtype):
        assert shape == (4220, 4760) and dtype == "|u1"
        return memoryview(("decoded-" + path.stem).encode("ascii"))

    monkeypatch.setattr(channel_checks, "_plane", decode)
    assert contract.validate(root, doc) == contract.check_receipt(doc)
    a, b = (doc["channels"][name] for name in NAMES)
    a["sha256"], b["sha256"] = b["sha256"], a["sha256"]
    with pytest.raises(ValueError, match=NAMES[0]):
        contract.validate(root, doc)

