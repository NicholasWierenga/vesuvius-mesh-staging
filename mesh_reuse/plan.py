"""Write only absent staged folders after checking a complete private export.

Reads ordinary folders only. Never opens a database or runs an importer.
An optional second export verifies the result on a separate scratch copy.
"""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import tempfile

import stage_tifxyz as stage
from .common import (check_file, checked_bundle, hashes, independent, pin,
                     publish, require, write_new)
from .match import batches, select


def check_output(root, raw, additions):
    expected = {"plan.json", "missing"} if additions else {"plan.json"}
    require({p.name for p in root.iterdir()} == expected
            and check_file(root/"plan.json").read_bytes() == raw, "prepared result changed")
    if additions:
        missing = stage.entries(stage.checked_path(root/"missing"), surfaces=True)
        require(set(missing) == {r["folder"] for r in additions}, "wrong set of input folders")
        for row in additions:
            require(hashes(missing[row["folder"]]) == row["files"], "a prepared file changed")


def check_transition(old, new, additions, retained, verified):
    before, after = old["position"], new["position"]
    n = len(additions)
    require(after == dict(before, commit_sequence=before["commit_sequence"] + n),
            "wrong store, generation or number of new commits")
    count = len(old["objects"])
    require(stage.manifest_bytes(old["objects"]) == stage.manifest_bytes(new["objects"][:count]),
            "a retained record, export, revision or channel changed")
    require({r["uuid"] for r in new["objects"][count:]} == {r["uuid"] for r in additions},
            "a new owner differs from the prepared set")
    require(all(r["source"] == {} and not r["channels"] for r in new["objects"][count:]),
            "unexpected source identity or channels on a new surface")
    check = {r["folder"]:r for r in verified}
    require(all(check[r["folder"]] == r for r in retained), "old owner map changed")


def run(originals, staged, bundle, output, *, namespace, volume, manifest_sha256, receipt_sha256,
        snapshot_sha256, prior=None, prior_sha256=None, mark_owner=None, mark_sha256=None,
        segment_parent=None, plan_sha256=None, after=None, after_sha256=None, after_snapshot_sha256=None):
    verify = plan_sha256 is not None
    require((after is not None) == (after_sha256 is not None) == (after_snapshot_sha256 is not None)
            and (after is None or verify), "after verification needs the original plan and both after pins")
    roots = [stage.checked_path(p) for p in (originals, staged, bundle)]
    originals, staged, bundle = roots
    if prior is not None:
        prior = stage.checked_path(prior)
        roots.append(prior)
    if after is not None:
        after = stage.checked_path(after)
        roots.append(after)
    dest = stage.checked_path(output, new=not verify)
    independent(dest, *roots)
    options = dict(prior=prior, prior_sha256=prior_sha256, mark_owner=mark_owner,
                   mark_sha256=mark_sha256, segment_parent=segment_parent)
    target = batches(originals, staged, namespace, volume, manifest_sha256, **options)
    before = checked_bundle(bundle, receipt_sha256, snapshot_sha256)
    retained, additions = select(target, bundle, before)
    data = dict(format="mesh-reuse-v1", namespace=namespace, volume=volume,
                manifest_sha256=manifest_sha256, prior_sha256=prior_sha256, snapshot_sha256=snapshot_sha256,
                capture_sha256=receipt_sha256, position=before["position"], segment_parent=segment_parent,
                retained=retained, additions=additions)
    raw = stage.manifest_bytes(data)
    digest = stage.sha(raw)
    result = dict(retained=len(retained), missing=len(additions), plan_sha256=digest)

    def recheck():
        stage.check_tree(originals, target["doc"], original=True)
        stage.check_tree(staged, target["doc"])
        if prior is not None:
            payload = check_file(prior/"staging.json").read_bytes()
            require(stage.sha(payload) == prior_sha256, "prior changed while checking")
            stage.check_tree(prior, stage.parse(payload))
        checked_bundle(bundle, receipt_sha256, snapshot_sha256)

    if verify:
        require(pin(plan_sha256) == digest, "untrusted plan or different inputs")
        check_output(dest, raw, additions)
        if after is not None:
            later = checked_bundle(after, after_sha256, after_snapshot_sha256)
            final, remaining = select(target, after, later)
            require(not remaining, "incomplete result")
            check_transition(before, later, additions, retained, final)
            checked_bundle(after, after_sha256, after_snapshot_sha256)
            result.update(verified_surfaces=len(final), remaining=0)
        recheck()
        check_output(dest, raw, additions)
    else:
        with tempfile.TemporaryDirectory(prefix=".mesh-check-", dir=dest.parent) as t:
            tree = Path(t)/"ready"
            tree.mkdir()
            for row in additions:
                name = row["folder"]
                folder = tree/"missing"/name
                folder.mkdir(parents=True)
                for file in row["files"]:
                    with (staged/name/file).open("rb") as src, (folder/file).open("xb") as dst:
                        shutil.copyfileobj(src, dst, length=1024*1024)
            write_new(tree/"plan.json", raw)
            check_output(tree, raw, additions)
            recheck()
            publish(tree, dest)
    return result


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    for f in ("originals", "staged", "bundle", "output"):
        p.add_argument(f, type=Path)
    for f in ("namespace", "volume", "manifest-sha256", "receipt-sha256", "snapshot-sha256"):
        p.add_argument("--"+f, required=True)
    p.add_argument("--prior", type=Path, help="earlier verified canonical stage, including any initial mark")
    p.add_argument("--after", type=Path, help="new capture of the closed result clone")
    p.add_argument("--plan-sha256", help="revalidate an existing result without writing")
    for f in ("prior-sha256", "segment-parent", "mark-owner", "mark-sha256", "after-sha256",
              "after-snapshot-sha256"):
        p.add_argument("--"+f)
    try:
        report = run(**vars(p.parse_args()))
        print(stage.manifest_bytes(report).decode("utf8"), end="")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, OverflowError) as e:
        p.exit(1, f"Stopped. {e}. Do not import. Verify the original owners, frame and history.\n")


if __name__ == "__main__":
    main()

