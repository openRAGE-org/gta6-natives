# GTA VI native database

A database of the **natives** that GTA VI scripts call: for each one its
address, argument and return shape, how often and where it is used, and — as
people work it out — a name, parameters and notes. The website
[natives-db.openrage.dev](https://natives-db.openrage.dev) is built from this data.

Status: first round. Addresses, counts and shapes are generated from the
scripts; **no native has a name yet.**

> Not affiliated with Rockstar Games. Work in progress, name, owner and licence
> of this repository are not decided yet (no `LICENSE` file on purpose).

## What a "native" is here

A GTA VI script (`.#script`) calls the game with the instruction `call_native`
(opcode 139): `address:u32, args:u8, returns:u8`. The address is the **RVA of a
function in the game's executable** (checked: see `docs/`), `args` the number
of 8-byte stack slots passed and `returns` the number of result slots.
There is no hash and no per-script index; one address names the same function
in every script of the build. How scripts are read comes from the
[OpenRAGE](https://github.com/Two-Play/openRAGE) project (PR #214,
`script6/bytecode.rs`).

## Builds

Everything is stored **per build** (`natives/<build-id>/`), because it is not
known yet whether addresses stay equal between versions or platforms. A build
is described in `builds/<build-id>.toml` (game, platform, version, executable
name, SHA-256 and size of the executable). Another platform or patch gets its
own folder; comparing builds is a later question.

Current: `xbox-scarlett-1.0.2.1`.

## Layout

```
builds/<build-id>.toml          description of a build
natives/<build-id>/
  build.json                    the same, as written by the scanner
  summary.json                  scan totals, conflicts, problems
  exe_check.json                addresses checked against the executable
  index.json                    compact table of all natives (for the website)
  natives/<address>.json        one file per native — the only files edited by hand
docs/analysis-<build-id>.md     generated evaluation
tools/                          scan_natives.py, verify_exe.py, analyze.py, build_site.py, opcodes.json
site/                           the website (plain HTML/CSS/JS, no build step)
```

### Data format (`format: 1`), `natives/<build>/natives/<address>.json`

| Field | Meaning | Set by |
|---|---|---|
| `address` | RVA in the executable, `0x` + 8 hex digits (also the file name) | scanner |
| `name` | name, or `null` while unknown | by hand |
| `return_type` | optional, free text | by hand |
| `args` | argument slots (8 bytes each) | scanner |
| `returns` | result slots | scanner |
| `params` | list of `{ "name", "type", "notes" }` for the arguments, in order; may be empty | by hand |
| `calls` | `call_native` instructions with this address in the whole build | scanner |
| `scripts` | number of scripts that call it | scanner |
| `shapes` | every `(args, returns)` pair seen, with its count (one entry if consistent) | scanner |
| `notes` | free text | by hand |
| `status` | absent, or `"verified"` once a second person has checked the hand-written fields | by hand, in its own pull request |
| `inferred` | guessed types per parameter and of the result, with confidence and evidence counts (see below) | `infer_types.py` |

Re-running the scanner updates the counted fields and **keeps** `name`,
`return_type`, `params`, `notes` and `inferred`. `index.json` repeats the columns
`address, name, args, returns, calls, scripts` as arrays, so a website does not
have to read 6 700 files.

## Producing the data

You need your own copy of the game. The scripts are in
`pack/story000/story000_script.rpf` (a virtual path in OpenRAGE); extract them with OpenRAGE (a version
with GTA VI script support) into a folder **outside this repository**:

```bash
openrage extract --expand-archives pack/story000/story000_script.rpf -o ~/gta6-scripts
```

Then (Python 3, no packages):

```bash
python3 -I tools/scan_natives.py --scripts ~/gta6-scripts --build builds/xbox-scarlett-1.0.2.1.toml
python3 -I tools/verify_exe.py --exe <game dir>/game_scarlett_master.exe --build-id xbox-scarlett-1.0.2.1
python3 -I tools/analyze.py --build-id xbox-scarlett-1.0.2.1
python3 -I tools/infer_types.py --scripts ~/gta6-scripts --build-id xbox-scarlett-1.0.2.1
```

### Inferred types

The script stores no types. `tools/infer_types.py` guesses them from usage: for
every call it reads the instructions before it backwards, one expression per
argument, and notes what made each value (a float or integer constant, a
comparison, the address of a variable, a text constant, a vector, the result of
another native, ...), and after the call how the result is used (as a
condition, in float maths, passed to another native, ...). Counted over all
calls this gives `inferred.params[i] = { type, confidence, samples, evidence }`
(`slots: 2` for a 16-byte value; `from` names the native whose result is
passed most often) and `inferred.returns`. About 80 % of the calls are read
completely; values loaded from variables carry no type and count only as
`load`. Two findings: many natives exchange **16-byte values** (two slots),
which looks like handles of 16 bytes, and vectors also take two slots.
These are guesses: hand-written `params` and `return_type` always win.

`tools/opcodes.json` is the opcode table (name and operand kinds by number)
from OpenRAGE's `script6/opcodes.rs`; the scanner needs it for the instruction
lengths. For a new build, add `builds/<id>.toml` and run the same three steps.

## Contributing names and parameters

Edit `natives/<build>/natives/<address>.json` (on the website: *Suggest a name or edit on GitHub*) and change
only `name`, `params`, `return_type` and `notes`. `tools/check_edits.py` runs on every pull request:

- hand-written fields must be valid (`name` in UPPER_SNAKE_CASE and unique in its build, at most one
  `params` entry per argument slot);
- generated fields (`args`, `calls`, `inferred`, ...) may only change in a rescan;
- `"status": "verified"` is set in a **separate** pull request that changes nothing else of that native,
  so the person who checks is not the person who wrote it.

The website marks every native written by hand: **community** (not checked yet) or **verified**, with the
last author, date and commit of a hand edit and everyone who made one, all taken from the git history.

## Website

`site/` is a static page that reads the JSON files above. `tools/build_site.py`
puts it together with the data into `_site/`; the workflow
`.github/workflows/pages.yml` does that on every push to `main` and deploys it
to GitHub Pages. To look at it locally:

```bash
python3 -I tools/build_site.py && python3 -m http.server -d _site 8000
```

## What must never be in this repository

**No game files, keys or extracted assets**: no `.#script`, `.rpf`, `.exe`,
`.dll`, no dumps, no decrypted or decompiled code, no strings or text taken
from the game, no archive keys. `.gitignore` blocks the usual extensions, but it
is not a guarantee — check before you commit.

Only **derived facts** belong here: addresses, counts, argument/return shapes,
hashes of the executable, and names, parameter descriptions and notes that
people worked out themselves.

## Open

- No native has a name. Ways in: the engine's other games (GTA V natives are
  named; many GTA VI natives may be successors), call patterns, script context,
  a script hook that can call an address and look at the result.
- Do addresses survive a patch, and are they the same on PC? Needs a second
  build; this is why the build is part of the data.
- `returns` is a slot count in the scripts' use; the interpreter itself only
  tests it for non-zero.
- Two addresses are no function start in `.pdata` (see `docs/`).

## Licence

- Data (`builds/`, `natives/`, `docs/`): [CC0 1.0](LICENSES/CC0-1.0.txt), public domain.
- Tools (`tools/`): [GPL-3.0-only](LICENSES/GPL-3.0-only.txt). `tools/opcodes.json` is derived from
  OpenRAGE's GPL-3.0 code (`script6/opcodes.rs`).
