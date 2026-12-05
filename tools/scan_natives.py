#!/usr/bin/env python3
"""Collect the `call_native` calls of GTA VI scripts into a native database.

Input: a folder of GTA VI scripts (`*.#script`, searched recursively) that you
extracted from your own copy of the game, e.g. with `openrage extract`.
Output: `natives/<build>/...` (see README.md). Nothing of the input is copied:
only addresses, counts, script *names as hashes* and argument/return shapes.

    python3 -I tools/scan_natives.py --scripts DIR --build builds/xbox-scarlett-1.0.2.1.toml

How a script is read (found by the OpenRAGE project, PR Two-Play/openRAGE#214):
  * resource file, pointers are relative to base 0x50000000;
  * code at ptr(0xE8), size u32(0xF8); script name hash u32(0x10);
  * opcode = LE word * 0x3315 mod 2^16;
  * operand byte i = (stored ^ key(i)) * 0x6D mod 256.
`call_native` (opcode 139) has operands (u32 address, u8 args, u8 returns).
The interpreter takes the address as a slot of the executable's code, the
second byte as the number of 8-byte argument slots and the third as whether a
result is stored.
"""

import argparse
import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

BASE = 0x5000_0000
CALL_NATIVE = 139
OPCODE_FACTOR = 0x3315
OPERAND_FACTOR = 0x6D
WIDTH = {"w": 2, "O": 2, "d": 4, "f": 4, "h": 4, "J": 4, "o": 4, "q": 8}
HERE = Path(__file__).resolve().parent
OPS = json.loads((HERE / "opcodes.json").read_text())
# opcode -> (name, total operand bytes, kinds)
INFO = [(n, sum(WIDTH.get(k, 1) for k in kinds), kinds) for n, kinds in OPS]
KEYS = [((((8 + i) & 15) << 4) | ((5 ^ i) & 15)) for i in range(16)]


def read_script(path):
    """Returns (name_hash, code bytes) of a GTA VI script, or None."""
    d = path.read_bytes()
    if len(d) < 0x170 or struct.unpack_from("<III", d, 0x18) != (0x6F, 0xEADBCE67, 0x5936CAB2):
        return None
    name_hash = struct.unpack_from("<I", d, 0x10)[0]
    ptr = struct.unpack_from("<Q", d, 0xE8)[0]
    size = struct.unpack_from("<I", d, 0xF8)[0]
    if not ptr or not size:
        return name_hash, b""
    off = ptr - BASE
    return name_hash, d[off : off + size]


def walk(code):
    """Yields (offset, opcode, operand bytes) until the end; raises on a bad opcode."""
    pc, n = 0, len(code)
    end = len(code.rstrip(b"\0"))  # the code ends in zero padding
    while pc < end:
        op = (code[pc] | code[pc + 1] << 8) * OPCODE_FACTOR & 0xFFFF
        if op >= len(INFO) or not INFO[op][0]:
            raise ValueError(f"opcode {op} at {pc:#x}")
        length = INFO[op][1]
        stored = code[pc + 2 : pc + 2 + length]
        if len(stored) < length:
            raise ValueError(f"cut off at {pc:#x}")
        yield pc, op, bytes((b ^ KEYS[i]) * OPERAND_FACTOR & 0xFF for i, b in enumerate(stored))
        pc += 2 + length


def parse_build(path):
    """A tiny TOML subset: `key = "string"` or `key = integer` lines."""
    info = {}
    for line in Path(path).read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = (s.strip() for s in line.split("=", 1))
            info[k] = v[1:-1] if v.startswith('"') else int(v)
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scripts", required=True, type=Path, help="folder with extracted *.#script files")
    ap.add_argument("--build", required=True, type=Path, help="build description (builds/*.toml)")
    ap.add_argument("--out", type=Path, default=HERE.parent / "natives", help="output folder (default: natives/)")
    args = ap.parse_args()

    build = parse_build(args.build)
    # address -> stats
    calls = Counter()
    scripts = defaultdict(set)  # address -> script hashes
    shapes = defaultdict(Counter)  # address -> {(args, returns): n}
    per_script = {}
    problems = []
    files = sorted(args.scripts.rglob("*.#script"))
    for path in files:
        s = read_script(path)
        if s is None:
            problems.append(f"{path.name}: not a GTA VI script")
            continue
        name_hash, code = s
        n = 0
        try:
            for _, op, o in walk(code):
                if op == CALL_NATIVE:
                    addr, a, r = struct.unpack("<IBB", o)
                    calls[addr] += 1
                    scripts[addr].add(name_hash)
                    shapes[addr][(a, r)] += 1
                    n += 1
        except ValueError as e:
            problems.append(f"{path.name}: {e}")
        per_script[name_hash] = n

    out = args.out / build["id"]
    out.mkdir(parents=True, exist_ok=True)

    # Existing hand-written fields (name, notes, params, ...) survive a rescan.
    nat_dir = out / "natives"
    nat_dir.mkdir(exist_ok=True)
    old = {f.stem: json.loads(f.read_text()) for f in nat_dir.glob("*.json")}

    natives = []
    for addr in sorted(calls):
        key = f"{addr:08x}"
        sh = shapes[addr]
        (a, r), _ = sh.most_common(1)[0]
        entry = {
            "address": f"0x{addr:08x}",
            "name": None,
            "args": a,
            "returns": r,
            "params": [],
            "calls": calls[addr],
            "scripts": len(scripts[addr]),
            "shapes": [{"args": x, "returns": y, "calls": c} for (x, y), c in sh.most_common()],
            "notes": "",
        }
        for field in ("name", "params", "notes", "return_type", "inferred"):
            if key in old and field in old[key]:
                entry[field] = old[key][field]
        natives.append(entry)
    for e in natives:
        (nat_dir / f"{e['address'][2:]}.json").write_text(json.dumps(e, indent=2) + "\n")

    total = sum(calls.values())
    inconsistent = [e["address"] for e in natives if len(e["shapes"]) > 1]
    summary = {
        "format": 1,
        "build": build["id"],
        "scripts_scanned": len(per_script),
        "scripts_with_natives": sum(1 for n in per_script.values() if n),
        "native_calls": total,
        "distinct_addresses": len(calls),
        "addresses_with_conflicting_shape": inconsistent,
        "addresses_in_one_script_only": sum(1 for e in natives if e["scripts"] == 1),
        "problems": problems,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out / "build.json").write_text(json.dumps({"format": 1, **build}, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "addresses_with_conflicting_shape"}, indent=1))
    print("conflicting shapes:", len(inconsistent), file=sys.stderr)


if __name__ == "__main__":
    main()
