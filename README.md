# Compiling Turing Machines into Redstone

A compiler that takes a Turing machine specification and emits a Minecraft
datapack which builds that machine's logic as a physical redstone circuit.
Nothing is placed by hand which means swapping the specification swaps the circuit.

Every emitted circuit is verified in Python *before* the game runs it, by a
simulator that models the restricted subset of redstone the construction is
built from. 

**Target: Minecraft Java Edition 1.21.4** (`pack_format` 61, singular
`function/` directory). Redstone semantics are not stable across releases.

---

## Quick start

```bash
python3 src/test_rom.py       # delta encoding vs the reference simulator
python3 src/test_rsim.py      # the redstone model itself
python3 src/test_tape.py      # the addressed tape, every pattern x address
```

Loading a pack into a world:

1. Copy `out/rom/` into `<world>/datapacks/` — you want
   `datapacks/rom/pack.mcmeta`, not one level deeper
2. `/reload`, then `/datapack list` to confirm
3. `/function rom:build` — `/function rom:clear` removes it

Use a throwaway **superflat creative world with cheats enabled**. Each build
air-clears its own bounding box first.

---

## What is built

| Subsystem | Blocks | Footprint | Status |
|---|---:|---|---|
| δ-ROM, parity (16 × 5, 22 connections) | 688 | 14×2×65 | built, verified |
| δ-ROM, `0ⁿ1ⁿ` (128 × 8, 72 connections) | 8,024 | 20×2×513 | built, verified |
| Address decoder, 4-bit (64 taps) | 3,356 | 50×6×77 | built, verified |
| Decoder + ROM, wired | 4,012 | 61×6×77 | built, verified |
| RS latch (one bit) | 119 | 11×6×17 | built, verified |
| Addressed tape, 8 cells | 5,257 | 100×8×192 | built, verified |
| Phase sequencer | — | — | **not built** |

Without the sequencer the machine does not step itself: δ is physically
realised and can be queried by hand, but it does not yet run. Also unbuilt
are the head-position counter and the write path from the ROM's output back
to the tape. The report covers why that gap is the load-bearing one.

## Generating

Each build air-clears its bounding box, so two at the same origin means the
second eats the first. **The origins below are chosen not to collide.**

```bash
python3 src/build.py rom machines/parity.json --origin 0 64 0 \
        --pack-format 61 --out out/rom --namespace rom --stagger

python3 src/build.py decoder --bits 4 --origin 100 64 0 \
        --pack-format 61 --out out/decoder --namespace dec --stagger

python3 src/build.py machine machines/parity.json --origin 0 64 100 \
        --pack-format 61 --out out/machine --namespace mach --stagger

python3 src/build.py latch  --origin 200 64 0 \
        --pack-format 61 --out out/latch --namespace latch

python3 src/build.py tape --cells 4 --origin 0 64 200 \
        --pack-format 61 --out out/tape --namespace tape --stagger
```

| Build | Stand at | Then run |
|---|---|---|
| ROM | `/tp 0 67 -6` | `/function rom:build` |
| Decoder | `/tp 120 72 30` | `/function dec:build` |
| Machine | `/tp 30 72 120` | `/function mach:build` |
| Latch | `/tp 198 71 3` | `/function latch:build` |
| Tape | `/tp 40 74 230` | `/function tape:build` |

`build.py plan <machine>` reports the circuit size a machine needs before you
commit to building it. `build.py smoketest` emits a circuit small enough to
check by eye, to prove generate → load → `/function` works on your setup.

**Demo sequence on the ROM:** address 6 (`even`, read `1`) → `10101`, address
10 (`odd`, read `1`) → `01101` — parity flipping back — then address 7
(`even`, read `_`) → `11111`, accept. Flip one lever at a time; the matrix
takes a one-hot address. All-dark rows are correct, not broken: reject is
state index 0, so an all-zero row *decodes to* reject.

---

## Verification

Eight suites, all passing.

| Suite | What it establishes |
|---|---|
| `test_tm` | Reference simulator agrees with brute-force deciders on all 2047 words of length ≤ 10, both machines |
| `test_rom` | Running from ROM bits alone — integers only, no symbol names, no δ lookup — reproduces the simulator on all 2047 words |
| `test_rsim` | The redstone model: decay, torch inversion, repeater direction, level changes, oscillation detection |
| `test_romgeom` | Emitted blocks match the table; simulated lamps match δ for all 16 rows |
| `test_decoder` | Every address selects exactly one row, at 2, 3 and 4 bits |
| `test_integrated` | All 16 transitions, binary-addressed |
| `test_latch` | Set, hold, reset, hold; exactly one torch lit, nothing oscillating |
| `test_tape` | Every pattern × every address, at 2 and 4 cells |

`rsim.py` is the reason the rest works. Five thousand blocks cannot be
debugged by looking at them — a faulty redstone circuit looks exactly like a
working one, with no error message and nothing highlighted. So the
construction is deliberately restricted to **levers, dust, lamps, repeaters,
torches and solid blocks**: no pistons, no comparators, no quasi-connectivity.
That subset is small enough to model honestly, and staying inside it is what
makes every circuit checkable before the game sees it.

It has caught, among others: an output bus 117 blocks long when dust dies
after 15; every repeater in the first ROM facing backwards; four tape select
lines shorted into one net; and an 8-bit machine whose last two output columns
received strength 0.

What it does **not** establish is that the model matches Minecraft. That has
been spot-checked in game, not proven.

> **The `facing` rule, for the record** — *"The direction from the output side
> to the input side of a repeater."* (Minecraft Wiki, *Block states*.) Signal
> travels **opposite** to `facing`: a repeater carrying signal south is
> `facing=north`. `out/orient` demonstrates this with four arms, two of which
> light.

---

## Layout

```
machines/parity.json       4 states, 4 symbols -> 16x5 ROM, 22 connections
machines/zeros_ones.json   9 states, 5 symbols -> 128x8 ROM, 72 connections
src/tm.py                  Reference simulator (the golden model)
src/rom.py                 delta -> ROM bit table (no geometry)
src/romgeom.py             ROM table -> blocks
src/rsim.py                Redstone propagation model
src/decoder.py             Binary address decoder
src/integrated.py          Decoder and ROM wired together
src/latch.py               RS latch
src/logic.py               Inverter and 2-input AND
src/tape.py                Addressed tape array
src/emit.py                Structure -> datapack mcfunctions
src/build.py               CLI (see Generating)
src/test_*.py              Eight suites (see Verification)
```

`rom.py` holds no coordinates, so the encoding can be tested exhaustively;
`romgeom.py` has no notion of δ, so the layout can be checked against the
table independently. The CLI resolves paths against the repository root, so it
runs the same from the repo root or from inside `src/`.

**Troubleshooting.** Pack missing from `/datapack list` → wrong `pack_format`,
wrong `function`/`functions` directory, or copied into a world you are not in.
`/function` not recognised → cheats not enabled. Lamps lit on rows that should
be dark → two levers on at once. A failed `setblock` prints an error for that
one command and the rest continues.
