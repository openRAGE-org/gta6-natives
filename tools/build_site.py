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


CTYPE = {"int": "int", "bool": "BOOL", "float": "float", "int64": "int64", "pointer": "Any*",
         "struct pointer": "struct*", "string": "const char*", "vector3": "Vector3", "unknown": "Any"}


def ctype(t, slots=1):
    """The short type name the site uses (keep in step with ctype() in site/app.js)."""
    if t in CTYPE:
        return CTYPE[t]
    if t == "native result":
        return f"Any{8 * slots}" if slots > 1 else "Any"
    if t.endswith("-byte value"):
        return "Any" + t.split("-")[0]
    return "Any"


def short_signature(n):
    """`(int, BOOL) -> Vector3` from the hand-written fields, else from the guesses."""
    inf = n.get("inferred") or {}
    if n.get("params"):
        ps = [p.get("type") or "Any" for p in n["params"]]
    elif inf.get("params") is not None:
        ps = [ctype(p["type"], p.get("slots", 1)) + ("?" if p["type"] != "unknown" and p.get("confidence", 0) < 0.8 else "")
              for p in inf["params"]]
    else:
        ps = ["Any"] * n["args"]
    if n.get("return_type"):
        ret = n["return_type"]
    elif n["returns"] == 0:
        ret = "void"
    elif inf.get("returns") and inf["returns"]["type"] != "unknown":
        r = inf["returns"]
        ret = ctype(r["type"], n["returns"]) + ("?" if r.get("confidence", 1) < 0.8 else "")
    else:
        ret = "Any" if n["returns"] == 1 else f"Any{8 * n['returns']}"
    return f"({', '.join(ps)}) -> {ret}"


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
        for name in ("summary.json", "build.json"):
            if (bdir / name).is_file():
                shutil.copy2(bdir / name, dest / name)
        sigs = {}
        for f in (bdir / "natives").glob("*.json"):
            n = json.loads(f.read_text())
            sigs[n["address"]] = short_signature(n)
            # Minified: the site does not need the indentation.
            (dest / "natives" / f.name).write_text(json.dumps(n, separators=(",", ":")))
        idx = json.loads((bdir / "index.json").read_text())
        idx["columns"].append("sig")
        for row in idx["natives"]:
            row.append(sigs.get(row[0], ""))
        (dest / "index.json").write_text(json.dumps(idx, separators=(",", ":")))
        builds.append({k: info.get(k) for k in ("id", "game", "platform", "version")})
    builds.sort(key=lambda b: version_key(b["version"]), reverse=True)
    (out / "data" / "builds.json").write_text(json.dumps({"format": 1, "builds": builds}))
    if args.cname:
        (out / "CNAME").write_text(args.cname + "\n")
    (out / ".nojekyll").write_text("")
    print(f"{out}: {len(builds)} build(s)")


if __name__ == "__main__":
    main()
