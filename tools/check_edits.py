#!/usr/bin/env python3
"""Check the native files: the fields people write, and what a change may touch.

    python3 -I tools/check_edits.py [--base origin/main]

Always: every native file has valid hand-written fields
  name         UPPER_SNAKE_CASE, unique in its build
  return_type  text
  params       a list of {"name", "type", "notes"} (text), at most one per argument slot
  notes        text
  status       absent or "verified"

With --base (a pull request): compared with the base,
  * generated fields (address, args, returns, calls, scripts, shapes, inferred)
    may only change together with the tools or a build's summary.json (a rescan);
  * "status": "verified" may only be set in a change that does not also edit the
    other hand-written fields of that native: who writes is not who checks.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HAND = ("name", "return_type", "params", "notes", "status")
GENERATED = ("address", "args", "returns", "calls", "scripts", "shapes", "inferred")
NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


def check_fields(path, n, errors):
    def err(msg):
        errors.append(f"{path.relative_to(ROOT)}: {msg}")

    if n.get("name") is not None and (not isinstance(n["name"], str) or not NAME.match(n["name"])):
        err(f"name {n['name']!r} is not UPPER_SNAKE_CASE")
    for k in ("return_type", "notes"):
        if k in n and not isinstance(n[k], str):
            err(f"{k} must be text")
    params = n.get("params", [])
    if not isinstance(params, list):
        err("params must be a list")
    else:
        for i, p in enumerate(params):
            if not isinstance(p, dict) or not all(isinstance(p.get(k, ""), str) for k in ("name", "type", "notes")):
                err(f"params[{i}] must be an object with text fields name, type, notes")
            elif set(p) - {"name", "type", "notes"}:
                err(f"params[{i}] has unknown fields {sorted(set(p) - {'name', 'type', 'notes'})}")
        if len(params) > n.get("args", 0):
            err(f"{len(params)} params, but only {n.get('args')} argument slots")
    if n.get("status") not in (None, "verified"):
        err('status must be absent or "verified"')
    if "address" in n and path.stem != n["address"][2:]:
        err("file name and address differ")


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", help="git ref to compare with (a pull request's base)")
    args = ap.parse_args()

    errors = []
    for bdir in sorted((ROOT / "natives").iterdir()):
        names = {}
        for f in sorted((bdir / "natives").glob("*.json")):
            n = json.loads(f.read_text())
            check_fields(f, n, errors)
            if n.get("name"):
                if n["name"] in names:
                    errors.append(f"{bdir.name}: name {n['name']} is used by {names[n['name']]} and {n['address']}")
                names[n["name"]] = n["address"]

    if args.base:
        changed = git("diff", "--name-only", f"{args.base}...HEAD").split()
        rescan = {p.split("/")[1] for p in changed if p.startswith("natives/") and p.endswith("/summary.json")}
        tools = any(p.startswith("tools/") for p in changed)
        for p in changed:
            parts = p.split("/")
            if len(parts) != 4 or parts[0] != "natives" or parts[2] != "natives" or not p.endswith(".json"):
                continue
            if not (ROOT / p).is_file():
                continue
            new = json.loads((ROOT / p).read_text())
            try:
                old = json.loads(git("show", f"{args.base}:{p}"))
            except subprocess.CalledProcessError:
                old = {}
            gen = [k for k in GENERATED if old.get(k) != new.get(k)]
            if gen and old and parts[1] not in rescan and not tools:
                errors.append(f"{p}: generated fields changed by hand: {', '.join(gen)} "
                              "(run the tools instead, or change them in a rescan)")
            if new.get("status") == "verified" and old.get("status") != "verified":
                edited = [k for k in HAND if k != "status" and old.get(k) != new.get(k)]
                if edited:
                    errors.append(f"{p}: verified in the same change that edits {', '.join(edited)}; "
                                  "verify in a separate pull request")

    for e in errors:
        print("error:", e)
    print(f"{len(errors)} problem(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
