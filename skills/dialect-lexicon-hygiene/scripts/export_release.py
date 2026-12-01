#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Config-driven Work -> Release exporter with strict copyright & leakage verification.

Copies only explicitly declared public files from a private work repo to a public release repo,
then verifies:
  1. Zero private underscore work files (_*.tsv, _*.json) exist in release.
  2. Zero forbidden gloss/translation/sentence columns exist in any exported TSV.
  3. NOTICE.md and a license file exist at the release root.

Manifest JSON schema:
  {
    "clean_dirs": ["data", "docs"],
    "files": [
      {"src": "data/dialect/方言.tsv", "dst": "data/dialect/方言.tsv"},
      {"src": "release/README.md", "dst": "README.md"},
      {"src": "release/NOTICE.md", "dst": "NOTICE.md"},
      {"src": "LICENSE-DATA", "dst": "LICENSE-DATA"}
    ]
  }

Usage:
  python3 export_release.py --manifest release.json --work-root . --release-root ../Public-Repo
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

FORBIDDEN_COL_SUBSTRS = ("釋義", "释义", "普通話", "普通话", "例句", "對譯", "对译", "definition", "gloss", "translation")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True, type=Path, help="Release manifest JSON")
    ap.add_argument("--work-root", required=True, type=Path, help="Private work repository root")
    ap.add_argument("--release-root", required=True, type=Path, help="Public release repository root")
    ap.add_argument("--dry-run", action="store_true", help="Validate without modifying release-root")
    args = ap.parse_args()

    cfg = json.loads(args.manifest.read_text(encoding="utf-8"))
    work = args.work_root.resolve()
    rel = args.release_root.resolve()

    # Pre-flight validation on source files
    errors = []
    pairs = []
    for item in cfg.get("files", []):
        src = work / item["src"]
        dst = rel / item["dst"]
        if not src.exists():
            errors.append(f"Missing source file: {src}")
            continue
        if dst.name.startswith("_"):
            errors.append(f"Forbidden private work filename in export: {item['dst']}")
        if src.suffix.lower() == ".tsv":
            lines = src.read_text(encoding="utf-8").splitlines()
            if not lines:
                errors.append(f"Empty TSV file in export: {item['src']}")
                continue
            header = lines[0].split("\t")
            for col in header:
                if any(bad in col.lower() for bad in FORBIDDEN_COL_SUBSTRS):
                    errors.append(f"Forbidden column '{col}' in {item['src']}")
        pairs.append((src, dst))

    dst_names = {Path(item["dst"]).name for item in cfg.get("files", [])}
    if "NOTICE.md" not in dst_names:
        errors.append("Release manifest must include NOTICE.md")
    if not any(n.startswith("LICENSE") for n in dst_names):
        errors.append("Release manifest must include a LICENSE* file")

    # Pre-flight check for stray private underscore files already in release-root
    # (outside clean_dirs that will be wiped) so --dry-run catches them before any rmtree.
    clean_dir_paths = [(rel / d).resolve() for d in cfg.get("clean_dirs", [])]
    if rel.exists():
        for p in sorted(rel.rglob("_*")):
            if ".git" in p.parts:
                continue
            rp = p.resolve()
            if any(rp == cd or cd in rp.parents for cd in clean_dir_paths):
                continue
            errors.append(f"Existing leaked underscore file in release-root (outside clean_dirs): {p.relative_to(rel)}")

    if errors:
        print("RELEASE VALIDATION FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    if args.dry_run:
        print(f"[dry-run] Validated {len(pairs)} files cleanly.")
        for d in cfg.get("clean_dirs", []):
            target_d = rel / d
            if target_d.exists():
                n_existing = sum(1 for x in target_d.rglob("*") if x.is_file())
                print(f"[dry-run] Would delete clean_dir '{d}' ({n_existing} existing file(s)) before copying.")
        return

    for d in cfg.get("clean_dirs", []):
        target_d = rel / d
        if target_d.exists():
            shutil.rmtree(target_d)

    for src, dst in pairs:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # Post-export leakage check
    leaks = [p for p in rel.rglob("_*") if ".git" not in p.parts]
    if leaks:
        print(f"ERROR: Found leaked underscore files in release: {leaks}", file=sys.stderr)
        sys.exit(1)

    print(f"Exported {len(pairs)} validated files to {rel} (0 leakage).")


if __name__ == "__main__":
    main()
