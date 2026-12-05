#!/usr/bin/env python3
"""Assemble the static website (natives-db.openrage.dev) into an output folder.

    python3 -I tools/build_site.py [--out _site] [--cname natives-db.openrage.dev]

Copies site/ and, per build, index.json, summary.json and natives/*.json to
<out>/data/<build>/, and writes <out>/data/builds.json (newest version first).
"""

import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def version_key(v):
    return [int(p) if p.isdigit() else p for p in str(v).split(".")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "_site")
    ap.add_argument("--cname", default="natives-db.openrage.dev")
    args = ap.parse_args()

    out = args.out
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "site", out)
    builds = []
    for bdir in sorted((ROOT / "natives").iterdir()):
        if not (bdir / "index.json").is_file():
            continue
        info = json.loads((bdir / "build.json").read_text())
        dest = out / "data" / bdir.name
        (dest / "natives").mkdir(parents=True)
        for name in ("index.json", "summary.json", "build.json"):
            if (bdir / name).is_file():
                shutil.copy2(bdir / name, dest / name)
        for f in (bdir / "natives").glob("*.json"):
            # Minified: the site does not need the indentation.
            (dest / "natives" / f.name).write_text(json.dumps(json.loads(f.read_text()), separators=(",", ":")))
        builds.append({k: info.get(k) for k in ("id", "game", "platform", "version")})
    builds.sort(key=lambda b: version_key(b["version"]), reverse=True)
    (out / "data" / "builds.json").write_text(json.dumps({"format": 1, "builds": builds}))
    if args.cname:
        (out / "CNAME").write_text(args.cname + "\n")
    (out / ".nojekyll").write_text("")
    print(f"{out}: {len(builds)} build(s)")


if __name__ == "__main__":
    main()
