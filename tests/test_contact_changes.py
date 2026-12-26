"""Synthetic PHerc. 139 contact diagnostics. No native runtime or data."""
import csv
from copy import deepcopy
import json
from pathlib import Path
from uuid import UUID, uuid5

import pytest

from recovery139.contact_changes import compare, digest, main


def uid(key):
    return str(uuid5(UUID(int=0), key))


def row(record, **extra):
    return dict(uuid=record["uuid"], kind=record["kind"], record=record,
                record_sha256=digest(record), meta_sha256=digest(record["meta"]), **extra)


def capture(seq, *edges):
    objects = []
    for name in ("p1", "p2", "s1", "s2"):
        is_pcl = name.startswith("p")
        record = dict(uuid=uid(name), name=name, kind="point_collection" if is_pcl else "surface",
                      meta={}, version=seq, retired=False)
        arrays = {"points": {"sha256": digest(name)}}
        if is_pcl:
            arrays["point_ids"] = {"sha256": digest([0, 1, 2, 3, 4, 5])}
        objects.append(row(record, retired=False, arrays=arrays, coordinates={},
                           geometry_revision=uid("payload" + name)))
    return dict(schema_version=1, namespace=uid("ns"), stage_sha256=digest("stage"),
                position=dict(store=uid("store"), generation=uid("generation"), commit_sequence=seq),
                objects=objects, relationships=list(edges))


def edge(name, pid, surface="s1", pcl="p1", reverse=False, approved="pending",
         version=1, detector="point-collection-surface", applicable=True):
    meta = dict(detector=dict(name=detector, version=version), anchor_index_space="point_id",
                point_collection_surface=dict(ij=[1, 2.75], selection="largest_area"))
    endpoints = [(uid(pcl), {"points": [{"array": "point_ids", "index": [pid]}]}),
                 (uid(surface), {"points": [{"array": "points", "index": [1, 2]}]})]
    if reverse:
        endpoints.reverse()
    (a, aa), (b, ba) = endpoints
    record = dict(kind="point-surface", uuid=uid(name), approval_state=approved, meta=meta,
                  a=a, b=b, a_anchor=aa, b_anchor=ba)
    return row(record, a=a, b=b, applicable=applicable)


def test_four_transitions_with_reordered_endpoints_and_revised_objects():
    old = capture(1, edge("aa", 0), edge("ab", 0, pcl="p2"), edge("ac", 1))
    new = capture(2, edge("ba", 0, reverse=True), edge("bb", 0, "s2", "p2"), edge("bc", 2))
    report = compare(old, new)
    assert report["comparable_keys"] == report["observed_keys"] == 4
    for key in ("retained_same", "switched_winners", "no_longer_linked", "newly_linked"):
        assert report[key] == 1
    assert report["geometric_ties"] == "unobservable"


def test_ambiguity_including_same_surface_and_other_active_links():
    old = capture(1, edge("a", 0), edge("b", 0), edge("c", 1), edge("d", 2), edge("e", 3))
    new = capture(2, edge("f", 1), edge("g", 1, "s2"), edge("h", 2, approved="approved"),
                  edge("i", 3, detector="manual"), edge("j", 4, approved="rejected"))
    result = compare(old, new)
    assert result["before_duplicate_keys"] == result["after_duplicate_keys"] == 1
    assert result["before_multiple_surfaces"] == 0 and result["after_multiple_surfaces"] == 1
    assert result["after_excluded_edges"] == 3
    assert result["ambiguous_keys"] == result["observed_keys"] == 4
    assert result["comparable_keys"] == 0


def test_bad_anchors_quarantine_collection_only_and_wrong_detector_version_is_unresolved():
    old = capture(1, edge("a", 1), edge("b", 2), edge("c", 3, pcl="p2"),
                  edge("d", 4, pcl="p2"), edge("e", 5, pcl="p2"))
    new = capture(2, edge("f", True), edge("g", 3, pcl="p2", version=2),
                  edge("h", 4, pcl="p2", applicable=False), edge("i", 5, pcl="p2"))
    result = compare(old, new)
    assert result["after_unkeyed_edges"] == 1 and result["unresolved_keys"] == 4
    assert result["retained_same"] == result["comparable_keys"] == 1
    assert result["no_longer_linked"] == 0


def test_refuse_wrong_domain_modified_records_and_repeated_relationships():
    old = capture(1, edge("a", 0))
    for mutate in (lambda x: x["position"].update(generation=uid("other")),
                   lambda x: x.update(stage_sha256=digest("other")),
                   lambda x: x["objects"][0].update(geometry_revision=uid("other")),
                   lambda x: x["relationships"][0]["record"].update(approval_state="rejected"),
                   lambda x: x["relationships"].append(x["relationships"][0])):
        new = deepcopy(old)
        mutate(new)
        with pytest.raises(ValueError):
            compare(old, new)


def test_cli_no_identifiers_no_overwrite(tmp_path, capsys):
    args = [str(tmp_path / item) for item in ("old.json", "new.json", "report.csv")]
    for seq, path in enumerate(args[:2]):
        Path(path).write_text(json.dumps(capture(seq, edge("private", 0))), encoding="utf-8")
    main(args)
    result = Path(args[2]).read_text(encoding="utf-8")
    assert next(csv.DictReader(result.splitlines()))["retained_same"] == "1"
    assert not any(word in result for word in [uid("private"), uid("p1"), uid("s1"), "point_ids"])
    with pytest.raises(SystemExit):
        main(args)
    assert Path(args[2]).read_text(encoding="utf-8") == result
    assert "new CSV destination" in capsys.readouterr().err
