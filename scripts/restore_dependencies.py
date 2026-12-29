"""Verify/restore pinned native inputs without downloading or overwriting changes."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe_path(root, relative):
    part = PurePosixPath(relative)
    if part.is_absolute() or not part.parts or any(x in ("..", ".git") or ":" in x or "\\" in x for x in part.parts):
        raise ValueError("Unsafe dependency path: " + relative)
    target = root.joinpath(*part.parts)
    # Never follow symlinks or Windows junctions into another tree.
    for item in (root, *target.parents, target):
        if item.exists() and (item.is_symlink() or getattr(item.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400):
            raise ValueError("Reparse point is not allowed: " + str(item))
        if item == root:
            continue
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Dependency escaped destination root")
    return target


def verify(root, entries):
    missing, changed = [], []
    for entry in entries:
        path = safe_path(root, entry["path"])
        if not path.is_file():
            missing.append(entry)
        elif path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
            changed.append(entry["path"])
    return missing, changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--bundle", type=Path, help="Exact retained RC ZIP; omitted = read-only verification")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    report = {"ok": False, "restored": 0}
    try:
        root = args.root.absolute()
        lock = json.loads((ROOT / "packaging/native-dependencies.lock.json").read_text(encoding="utf-8"))
        if lock["format"] != 1:
            raise ValueError("Unsupported dependency lock format")
        entries = lock["files"]
        if len({x["path"].casefold() for x in entries}) != len(entries):
            raise ValueError("Duplicate dependency paths")
        missing, changed = verify(root, entries)
        if changed:
            raise ValueError("Refusing to overwrite changed inputs: " + ", ".join(changed))
        if args.bundle:
            git_missing = [x["path"] for x in missing if x["management"] == "git"]
            if git_missing:
                raise ValueError("Restore tracked inputs from Git first: " + ", ".join(git_missing))
            archive = lock["archive"]
            if args.bundle.stat().st_size != archive["bytes"] or digest(args.bundle) != archive["sha256"]:
                raise ValueError("RC archive SHA256/size mismatch")
            with zipfile.ZipFile(args.bundle) as bundle:
                # Validate all requested members before any destination write.
                for entry in missing:
                    if entry["management"] != "rc-bundle":
                        raise ValueError("Unknown management policy")
                    info = bundle.getinfo(entry["member"])
                    if info.file_size != entry["bytes"]:
                        raise ValueError("Archive member size mismatch: " + entry["path"])
                    h = hashlib.sha256()
                    with bundle.open(info) as stream:
                        for block in iter(lambda: stream.read(1024 * 1024), b""):
                            h.update(block)
                    if h.hexdigest() != entry["sha256"]:
                        raise ValueError("Archive member SHA256 mismatch: " + entry["path"])
                for entry in missing:
                    target = safe_path(root, entry["path"])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    safe_path(root, entry["path"])
                    temporary = None
                    try:
                        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".restore-", delete=False) as out:
                            temporary = Path(out.name)
                            with bundle.open(entry["member"]) as stream:
                                for block in iter(lambda: stream.read(1024 * 1024), b""):
                                    out.write(block)
                        if digest(temporary) != entry["sha256"]:
                            raise ValueError("Extracted SHA256 mismatch")
                        # Windows rename refuses existing destinations; never replace local changes.
                        if target.exists():
                            raise ValueError("Destination appeared during restore: " + entry["path"])
                        temporary.rename(target)
                        report["restored"] += 1
                    finally:
                        if temporary is not None and temporary.exists():
                            temporary.unlink()
            missing, changed = verify(root, entries)
        report.update({"checked": len(entries), "missing": [x["path"] for x in missing], "changed": changed,
                       "ok": not missing and not changed})
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        report["error"] = str(error)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
