#!/usr/bin/env python3
"""Guess the argument and result types of natives from how the scripts call them.

    python3 -I tools/infer_types.py --scripts DIR --build-id xbox-scarlett-1.0.2.1

Run it after scan_natives.py. For every `call_native` the instructions before it
are read backwards as expressions, one per argument slot, and the instruction
that made each slot is noted: a float constant, an integer constant, a float or
integer operation, the address of a variable, a text constant, the result of
another native, ... After the call, the instruction that uses the result is
noted the same way (a float comparison, a conditional jump, ...).
Over all calls of a native the evidence is counted, and the field `inferred`
of natives/<build>/natives/<address>.json gets the guess per slot, how sure it
is and the counts. Hand-written fields are not touched. Only derived facts are
written; nothing of the scripts is copied.

These are guesses from usage, not facts: an integer 0 passed for a float
parameter, a handle kept in a variable, or an expression the reader does not
understand all give no or wrong evidence. The site shows them as "inferred".
"""

import argparse
import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scan_natives as sn  # noqa: E402

NAMES = [n for n, _ in sn.OPS]
CALL_NATIVE = 139

# ---- What an instruction does to the stack: (pops, [(slots, evidence)]) or None
# when unknown. "Evidence" is a short tag that says what the value is.

def _cat(name, opnds):
    n = name
    # --- leaves: nothing popped
    if n in ("push_f1", "push_f32"):
        return 0, [(1, "float_const")]
    if n in ("push_0", "push_1"):
        return 0, [(1, "int01_const")]
    if n.startswith("push_") and n[5:] in ("2", "3", "4", "5", "6", "7", "8", "9", "m1", "u8", "i32", "bit"):
        if n == "push_u8" and opnds[0] in (0, 1):
            return 0, [(1, "int01_const")]
        if n == "push_i32":
            v = struct.unpack("<i", opnds[:4])[0]
            if v in (0, 1):
                return 0, [(1, "int01_const")]
        return 0, [(1, "int_const")]
    if n == "push_i64":
        return 0, [(1, "int64_const")]
    if n == "push_data":
        return 0, [(1, "data_const")]
    if n == "push_vec3":
        return 0, [(2, "vec_const")]
    if n in ("push_i32x4", "push_u8x4"):  # four values, the last on top
        return 0, [(1, "int_const")] * 4
    if n in ("local_addr", "arg_addr", "global_addr", "stack_addr", "global_read_addr"):
        return 0, [(1, "address")]
    if n.startswith(("arg_get", "local_get")) \
            or n.startswith(("global_get_", "global_read_", "this_get_", "this_raw_get_", "stk_get_")):
        if n in ("arg_get_n", "local_get_n", "arg_get_wide", "local_get_wide") and len(opnds) == 2 \
                and 1 <= opnds[1] <= 8:
            return 0, [(opnds[1], "var")]
        if n.endswith("_n") or "_vec" in n:
            if "_vec" in n:
                return (1 if n.startswith(("stk_",)) else 0), [(2, "vec_var")]
            return None
        if n.startswith(("stk_get",)):
            return None
        return 0, [(1, "var" + _width(n))]
    # --- one popped (a base pointer or an operand)
    if n == "obj_get_n" and len(opnds) == 2 and 1 <= opnds[1] <= 8:
        return 1, [(opnds[1], "field")]
    if n.startswith(("obj_get_", "ext_get_", "ptr_get_")) and not n.endswith("_n"):
        if n.endswith("_vec"):
            return 1, [(2, "vec_var")]
        return 1, [(1, "field" + _width(n))]
    if n in ("obj_addr", "ptr_add", "array_addr_1"):
        return 1, [(1, "address")]
    if n.startswith("load_") and n != "load_n" and n != "load_at":
        return 1, [(1, "field" + _width(n))]
    if n in ("not_i32", "not_i64", "bool_i32", "bool_i64"):
        return 1, [(1, "bool_op")]
    if n in ("neg_f32", "abs_f32", "sqrt_f32", "sqr_f32", "round_f32", "floor_f32", "ceil_f32", "sign_f32",
             "i32_to_f32", "u32_to_f32", "i64_to_f32", "u64_to_f32", "f64_to_f32"):
        return 1, [(1, "float_op")]
    if n in ("neg_i32", "neg_i64", "abs_i32", "abs_i64", "sign_i32", "sign_i64", "f32_to_i32", "f64_to_i32",
             "f32_to_i64", "f64_to_i64", "i32_to_i64", "u32_to_i64", "sext8", "zext8", "sext16", "zext16",
             "bnot_i32", "bnot_i64", "inc_i32", "dec_i32", "array_len", "array_len_i64"):
        return 1, [(1, "int_op")]
    if n in ("vec_dot3", "vec_dot4"):
        return 4, [(1, "float_op")]
    if n in ("vec_normalize3", "vec_normalize4"):
        return 2, [(2, "vec_op")]
    if n == "vec3_make":
        return 3, [(2, "vec_op")]
    if n == "vec_splat":
        return 1, [(2, "vec_op")]
    if n in ("vec_add", "vec_sub", "vec_mul", "vec_div", "vec_min", "vec_max"):
        return 4, [(2, "vec_op")]
    if n == "vec_scale":
        return 3, [(2, "vec_op")]
    # --- two popped
    base = n.rsplit("_", 1)
    if len(base) == 2 and base[1] in ("i32", "u32", "i64", "u64", "f32", "f64"):
        op, ty = base
        if op in ("eq", "ne", "gt", "ge", "lt", "le"):
            return 2, [(1, "bool_op")]
        if op in ("add", "sub", "mul", "div", "mod", "and", "or", "xor", "shl", "sar", "shr", "pow", "max", "min"):
            return 2, [(1, "float_op" if ty.startswith("f") else "int_op")]
        if op == "clamp":
            return 3, [(1, "float_op" if ty.startswith("f") else "int_op")]
    if n == "lerp_f32":
        return 3, [(1, "float_op")]
    if n.startswith("array_get_") and n != "array_get_n":
        return 2, [(1, "field" + _width(n))]
    if n == "array_addr":
        return 2, [(1, "address")]
    # A field store that keeps the object: (object, value) -> object.
    if n.startswith(("obj_set_", "ptr_set_")) and not n.endswith(("_n", "_ref")):
        return (3 if n.endswith("_vec") else 2), [(1, "struct_address")]
    return None


def _width(n):
    for suf, w in (("_s8", "8"), ("_u8", "8"), ("_s16", "16"), ("_u16", "16"), ("_i32", "32"), ("_i64", "64")):
        if n.endswith(suf):
            return w
    return ""


EFFECT = {}


def effect(op, opnds):
    if op == CALL_NATIVE:
        addr, a, r = struct.unpack("<IBB", opnds)
        return a, [(r, f"native:{addr:08x}")] if r else []
    if op in (24, 25, 26, 27, 28, 29, 30, 23, 396):  # local_set*: one popped, nothing pushed
        return 1, []
    key = (op, opnds) if NAMES[op] in ("push_u8", "push_i32") else op
    if key not in EFFECT:
        EFFECT[key] = _cat(NAMES[op], opnds)
    return EFFECT[key]


STOP = {"jmp", "jz", "jnz", "jz_i64", "jnz_i64", "switch", "ret", "ret_value", "ret_n", "enter", "enter_aligned",
        "enter_wide", "call", "call_method"}


def read_back(ins, i, need):
    """Reads `need` slots backwards from instruction i (exclusive). Returns a list
    of (slots, evidence) from the top of the stack down, possibly shorter than
    asked when an instruction is not understood."""
    out = []
    pos = i - 1
    got = 0
    while got < need and pos >= 0:
        _, op, o = ins[pos]
        if NAMES[op] in STOP or (NAMES[op].startswith("j") and NAMES[op][1] in "eglnz"):
            break
        if NAMES[op] == "local_put":  # store and keep: the value below is the value
            pos -= 1
            continue
        eff = effect(op, o)
        if eff is None:
            break
        pops, pushes = eff
        if not pushes:
            break  # a statement, not part of an expression
        for slots, ev in reversed(pushes):
            out.append((slots, ev))
            got += slots
        pos = skip_back(ins, pos, pops)
        if pos is None:
            break
    return out


def skip_back(ins, pos, pops):
    """The position before the instructions that made `pops` slots ending at pos-1."""
    pos -= 1
    while pops > 0:
        if pos < 0:
            return None
        _, op, o = ins[pos]
        name = NAMES[op]
        if name in STOP or (name.startswith("j") and name[1] in "eglnz"):
            return None
        if name == "local_put":
            pos -= 1
            continue
        eff = effect(op, o)
        if eff is None or not eff[1]:
            return None
        p, pushes = eff
        pops -= sum(w for w, _ in pushes)
        if pops < 0:
            return None
        pos = skip_back(ins, pos, p)
        if pos is None:
            return None
    return pos


def use_forward(ins, i, slots):
    """What uses the result of the call at i: an evidence tag or None."""
    depth = slots - 1  # top slot of the result
    for j in range(i + 1, min(i + 10, len(ins))):
        _, op, o = ins[j]
        name = NAMES[op]
        if name in ("jz", "jnz", "jz_i64", "jnz_i64"):
            return "bool_use" if depth == 0 else None
        if name in ("drop", "drop_n"):
            return "dropped" if depth == 0 else None
        if name in STOP or name.startswith("j"):
            if name.endswith(("f32", "f64")) and depth <= 1:
                return "float_use"
            if name.endswith(("i32", "u32", "i64", "u64")) and depth <= 1:
                return "int_use"
            return None
        if op == CALL_NATIVE:
            addr, a, r = struct.unpack("<IBB", o)
            if depth < a:
                return f"arg_of:{addr:08x}:{a - 1 - depth}"
            depth += r - a
            continue
        if name.endswith("_vec") or name.startswith("vec"):
            return "vec_use" if depth <= 1 else None
        eff = effect(op, o)
        if eff is None:
            return None
        pops, pushes = eff
        if depth < pops:
            if not pushes:
                return "stored"
            ev = pushes[0][1]
            if ev in ("float_op", "bool_op", "int_op") and name.endswith(("f32", "f64")):
                return "float_use"
            if ev == "float_op":
                return "float_use"
            if ev in ("int_op", "bool_op"):
                return "int_use"
            if ev == "struct_address":
                return "stored"
            return None
        depth += sum(s for s, _ in pushes) - pops
    return None


# ---- Turning counted evidence into a guess

def guess_param(ev: Counter, width):
    typed = {k: v for k, v in ev.items() if k not in ("var", "var32", "var64", "var8", "var16", "field", "field8",
                                                       "field16", "field32", "field64")}
    total = sum(ev.values())
    if not total:
        return None
    srcs = Counter({k[7:]: v for k, v in typed.items() if k.startswith("native:")})
    groups = Counter()
    for k, v in typed.items():
        g = {"float_const": "float", "float_op": "float", "int_const": "int", "int01_const": "int01",
             "int64_const": "int64", "int_op": "int", "bool_op": "bool", "address": "pointer",
             "struct_address": "struct pointer", "data_const": "string", "vec_const": "vector3",
             "vec_op": "vector3", "vec_var": "vector3"}.get(k)
        if g is None and k.startswith("native:"):
            g = "native result"
        if g:
            groups[g] += v
    loads = Counter()
    for k, v in ev.items():
        if k.startswith(("var", "field")):
            loads[k.lstrip("varfield") or "?"] += v
    t, conf = "unknown", 0.0
    if width > 1:
        if groups:
            best, n = groups.most_common(1)[0]
            t = best if best in ("vector3", "native result") else f"{8 * width}-byte value"
            conf = n / sum(groups.values())
        else:
            t = f"{8 * width}-byte value"
    elif groups:
        # 0 and 1 count for whichever of int, bool or float wins; alone they mean bool.
        g = Counter(groups)
        n01 = g.pop("int01", 0)
        if g:
            best, n = g.most_common(1)[0]
            if best in ("int", "bool"):
                n += n01
            t = best
            conf = n / (sum(g.values()) + n01)
        else:
            t, conf = "bool", 1.0
        if t == "int" and groups.get("bool", 0) and groups["bool"] >= groups.get("int", 0):
            t = "bool"
    out = {"type": t, "confidence": round(conf, 2), "samples": total}
    if width > 1:
        out["slots"] = width
    if t == "native result" and srcs:
        top, c = srcs.most_common(1)[0]
        out["from"] = "0x" + top
        out["from_share"] = round(c / sum(srcs.values()), 2)
    ev_out = dict(sorted(((k, v) for k, v in groups.items()), key=lambda kv: -kv[1]))
    if loads:
        ev_out["load"] = sum(loads.values())
    out["evidence"] = ev_out
    return out


def guess_return(ev: Counter, r):
    if r == 0:
        return None
    total = sum(ev.values())
    g = Counter()
    for k, v in ev.items():
        if k.startswith("arg_of:"):
            g["argument"] += v
        else:
            g[k] += v
    t, conf = "unknown", 0.0
    used = {k: v for k, v in g.items() if k not in ("stored", "dropped", "argument")}
    if r >= 2:
        # A 16-byte result: a vector if it is often used as one, else unknown.
        seen = g.get("vec_use", 0) + g.get("argument", 0) + g.get("stored", 0)
        share = g.get("vec_use", 0) / max(seen, 1)
        t, conf = ("vector3", share) if share >= 0.1 else (f"{8 * r}-byte value", 1 - share)
        used = {"vec_use": g.get("vec_use", 0)}
    elif used:
        best = max(used, key=used.get)
        t = {"float_use": "float", "bool_use": "bool", "int_use": "int", "vec_use": "vector3"}.get(best, "unknown")
        if t == "bool" and used.get("int_use", 0) > used["bool_use"] / 4:
            t = "int"
        conf = used[best] / sum(used.values())
    out = {"type": t, "samples": total}
    if used:
        out["confidence"] = round(conf, 2)
    args = Counter({k[7:]: v for k, v in ev.items() if k.startswith("arg_of:")})
    if args:
        (addr_slot, c) = args.most_common(1)[0]
        addr, slot = addr_slot.split(":")
        out["passed_to"] = {"native": "0x" + addr, "slot": int(slot), "calls": c}
    out["evidence"] = dict(sorted(g.items(), key=lambda kv: -kv[1]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scripts", required=True, type=Path)
    ap.add_argument("--build-id", required=True)
    ap.add_argument("--data", type=Path, default=HERE.parent / "natives")
    args = ap.parse_args()

    # addr -> first slot -> width in slots -> evidence counts
    param_ev = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    ret_ev = defaultdict(Counter)
    shape = {}
    calls = read = over = 0
    for path in sorted(args.scripts.rglob("*.#script")):
        s = sn.read_script(path)
        if not s or not s[1]:
            continue
        try:
            ins = list(sn.walk(s[1]))
        except ValueError:
            continue
        for i, (_, op, o) in enumerate(ins):
            if op != CALL_NATIVE:
                continue
            addr, a, r = struct.unpack("<IBB", o)
            shape[addr] = (a, r)
            calls += 1
            vals = read_back(ins, i, a)
            slot = a  # slots are counted from the top: the last argument first
            for slots, ev in vals:
                slot -= slots
                if slot < 0:
                    break
                param_ev[addr][slot][slots][ev] += 1
            got = sum(s for s, _ in vals)
            if got == a:
                read += 1
            elif got > a:
                over += 1
            if r:
                u = use_forward(ins, i, r)
                if u:
                    ret_ev[addr][u] += 1

    nat_dir = args.data / args.build_id / "natives"
    stats = Counter()
    for f in sorted(nat_dir.glob("*.json")):
        n = json.loads(f.read_text())
        addr = int(n["address"], 16)
        a, r = n["args"], n["returns"]
        params = []
        slot = 0
        while slot < a:
            # The width most often seen for a value that starts in this slot.
            by_width = {w: c for w, c in param_ev[addr][slot].items() if slot + w <= a}
            width = max(by_width, key=lambda w: (sum(by_width[w].values()), -w)) if by_width else 1
            g = guess_param(by_width.get(width, Counter()), width)
            params.append(g or {"type": "unknown", "confidence": 0.0, "samples": 0})
            slot += width
        ret = guess_return(ret_ev[addr], r)
        inferred = {"method": "script-usage-2", "params": params}
        if ret:
            inferred["returns"] = ret
        n["inferred"] = inferred
        f.write_text(json.dumps(n, indent=2) + "\n")
        for p in params:
            stats[p["type"]] += 1
    print(json.dumps({"calls": calls, "calls_fully_read": read, "share": round(read / max(calls, 1), 3), "overshoot": over,
                      "param_types": stats.most_common()}, indent=1))


if __name__ == "__main__":
    main()
