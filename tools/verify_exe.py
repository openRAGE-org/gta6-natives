#!/usr/bin/env python3
"""Check the native addresses of a build against the game's executable (PE).

    python3 -I tools/verify_exe.py --exe /path/to/game.exe --build-id xbox-scarlett-1.0.2.1

Writes `natives/<build>/exe_check.json`: how many addresses lie in `.text`, how
many are the start of a function in the exception table (`.pdata`), and which
ones are not. Only these counts and addresses are stored, nothing of the exe.
"""
import argparse, hashlib, json, struct
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--exe", required=True, type=Path)
ap.add_argument("--build-id", required=True)
ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent / "natives")
a = ap.parse_args()

out = a.root / a.build_id
natives = [json.loads(f.read_text())["address"] for f in sorted((out / "natives").glob("*.json"))]
addrs = [int(x, 16) for x in natives]
want = json.loads((out / "build.json").read_text()).get("executable_sha256")

data = a.exe.read_bytes()
sha = hashlib.sha256(data).hexdigest()
pe = struct.unpack_from("<I", data, 0x3C)[0]
n_sec, opt_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
secs = {}
for i in range(n_sec):
    o = pe + 24 + opt_size + 40 * i
    name = data[o : o + 8].rstrip(b"\0").decode()
    vsize, va, rsize, raw = struct.unpack_from("<IIII", data, o + 8)
    secs.setdefault(name, (va, vsize, raw))
tva, tsize, _ = secs[".text"]
pva, psize, praw = secs[".pdata"]
starts = {struct.unpack_from("<I", data, praw + i)[0] for i in range(0, psize - 11, 12)}
in_text = [x for x in addrs if tva <= x < tva + tsize]
bad = [f"0x{x:08x}" for x in addrs if x not in starts]
res = {
    "format": 1,
    "executable_sha256": sha,
    "matches_build": sha == want,
    "addresses": len(addrs),
    "in_text": len(in_text),
    "aligned_16": sum(x % 16 == 0 for x in addrs),
    "function_starts_in_pdata": len(addrs) - len(bad),
    "not_function_starts": bad,
    "pdata_functions": len(starts),
}
(out / "exe_check.json").write_text(json.dumps(res, indent=2) + "\n")
print(json.dumps(res, indent=1))
