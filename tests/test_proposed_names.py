"""Literal forward names for the pinned segment_ink helper. No helper or data needed."""

import pytest

from ink_owner.plan import preview_name


@pytest.mark.parametrize("literal,stored", [
    ("Reader-V3", "ink_reader_v3"),
    ("reader_v3", "ink_reader_v3"),
    ("  READER. !?--V3..", "ink_reader_v3"),
    ("_Ink_Reader_V3_", "ink_reader_v3"),
    ("Ink-Reader---V3", "ink_reader_v3"),
    ("ink", "ink"),
    ("iNk", "ink"),
    ("___Ink_._", "ink"),
    ("Ink9um-S43", "ink_ink9um_s43"),
    ("INKED", "ink_inked"),
    ("reader__v3", "ink_reader__v3"),
    ("Ink__Reader-V3", "ink__reader_v3"),
    ("Reader-_-V3", "ink_reader___v3"),
    ("0", "ink_0"),
    ("A" * 60, "ink_" + "a" * 60),
    ("INK_" + "B" * 60, "ink_" + "b" * 60),
])
def test_forward_key_and_collision(literal, stored):
    assert preview_name(literal, ["ink_independent"]) == stored
    existing = ["ink_independent", stored]
    with pytest.raises(ValueError, match=stored):
        preview_name(literal, existing)
    assert existing == ["ink_independent", stored]


def test_forward_only_and_literal_underscores():
    # A reverse run adds its own suffix. Check that exact name separately.
    existing = ["ink_reader_v3_reverse", "ink_reader__v3"]
    assert preview_name("Reader-V3", existing) == "ink_reader_v3"
    with pytest.raises(ValueError, match="ink_reader_v3_reverse"):
        preview_name("Reader-V3_reverse", existing)


@pytest.mark.parametrize("literal", [
    None, 7, b"ink", "", " ", "---", "___", "._!._",
    "Reader-V3\n", "a\tb", "\x00", "\x7f", "r\u00e9ader", "\u0130nk",
    "Reader\u200bV3", "A" * 61, "INK_" + "B" * 61,
])
def test_unsupported_forward_name_is_refused(literal):
    with pytest.raises(ValueError):
        preview_name(literal, ["ink_independent"])

