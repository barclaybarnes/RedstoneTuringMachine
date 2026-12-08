# Compiling Turing Machines into Redstone

A compiler that takes a Turing machine specification and emits a Minecraft
datapack which builds that machine's transition function as a physical
redstone circuit.

**Target version: Minecraft Java Edition 1.21.4** (`pack_format` 61, singular
`function/` directory). Pinned deliberately — redstone semantics are not
stable across releases.

---

## Quick start

The datapacks are already built in `out/`. Python is only needed to change a
machine or regenerate.

```bash
python3 src/test_tm.py        # reference simulator vs brute force
python3 src/test_rom.py       # ROM encoding vs reference simulator
python3 src/test_romgeom.py   # emitted circuit, structure AND behaviour
```

Loading a pack:

1. Copy `out/rom/` into `<world>/datapacks/`
2. `/reload`, then `/datapack list` to confirm
3. `/function rom:build` — `/function rom:clear` removes it

Use a throwaway **superflat creative world with cheats enabled**. `/function`
needs cheats; for an existing world, Esc → Open to LAN → Allow Cheats → Start
LAN World. The build air-clears its own bounding box first.

| Pack | Namespace | What it is |
|---|---|---|
| `out/rom` | `rom` | Parity δ-ROM, 688 blocks, 14 × 2 × 65 |
| `out/orient` | `orient` | Repeater `facing` demonstration, 64 blocks |

---

## Reading the matrix

Each address row is an independent strip, all on one level at `y=65`:

```
lever ──dust──┬─────┬─────┬─────┬─────┐
              │     │     │     │     │   connection present = bit is 1
            lamp  lamp  lamp  lamp  lamp
             S0    S1    W0    W1   DIR
```

| Element | Where |
|---|---|
| Address levers | `x=0`, one per row, every 4 blocks in +z |
| Row labels (signs) | `x=-2`, beside each lever |
| Output columns | `x = 3, 5, 7, 9, 11` |
| Connections | 1 block south of the row line |
| Lamps | 2 blocks south of the row line |
| Column headings | `z=-2` |

Bits read west to east: two state bits, two write-symbol bits, one direction
bit (lit = R, dark = L).

**Flip one lever at a time.** The matrix takes a one-hot address.

### Reference table

Every row below was verified by simulating the emitted circuit — see
*Verification* — not by reading it off the transition table.

| addr | lever z | state | read | lamps | → next | write | dir |
|---:|---:|---|---|---|---|---|---|
| 0 | 0 | reject | `>` | `00000` | reject | `>` | L |
| 1 | 4 | reject | `0` | `00000` | reject | `>` | L |
| 2 | 8 | reject | `1` | `00000` | reject | `>` | L |
| 3 | 12 | reject | `_` | `00000` | reject | `>` | L |
| **4** | **16** | even | `>` | `01001` | even | `>` | R |
| **5** | **20** | even | `0` | `01011` | even | `0` | R |
| **6** | **24** | even | `1` | `10101` | odd | `1` | R |
| **7** | **28** | even | `_` | `11111` | accept | `_` | R |
| 8 | 32 | odd | `>` | `00000` | reject | `>` | L |
| **9** | **36** | odd | `0` | `10011` | odd | `0` | R |
| **10** | **40** | odd | `1` | `01101` | even | `1` | R |
| **11** | **44** | odd | `_` | `00111` | reject | `_` | R |
| 12 | 48 | accept | `>` | `00000` | reject | `>` | L |
| 13 | 52 | accept | `0` | `00000` | reject | `>` | L |
| 14 | 56 | accept | `1` | `00000` | reject | `>` | L |
| 15 | 60 | accept | `_` | `00000` | reject | `>` | L |

The seven bold rows are the machine's actual transitions. **The all-dark rows
are correct, not broken** — reject and accept are halting states with no
outgoing transitions, and `odd` on `>` never occurs because the machine only
moves right. Reject is deliberately assigned state index 0, so an all-zero row
*decodes to* reject: unspecified addresses fall through to rejection with no
extra circuitry, matching what the reference simulator does with a missing
transition.

**Demo sequence:** addr 6 (`even`,`1`) → `10101`, addr 10 (`odd`,`1`) →
`01101` — parity flipping back — then addr 7 (`even`,`_`) → `11111`, accept.

---

## Verification

Three suites. The third is the one that earns its keep.

- **`test_tm.py`** — the reference simulator agrees with brute-force deciders
  on all 2047 words of length ≤ 10, for both machines.
- **`test_rom.py`** — running the machine from ROM bits alone (integer
  addresses, no symbol names, no δ lookup: exactly the information the
  redstone has) reproduces the reference simulator on all 2047 words.
- **`test_romgeom.py`** — structural checks on the emitted blocks, *and* a
  propagation model that switches on each lever in turn and works out which
  lamps light, compared against the ROM table.

The propagation model implements three rules: dust beside an active lever is
at strength 15, dust takes strength−1 from adjacent dust, and a repeater whose
input sees ≥ 1 drives its output to 15. That is a faithful model of this
circuit — not of redstone in general — and it is only faithful because the
build was restricted to levers, dust, lamps and in-line repeaters on a single
level. No torches, no vertical runs, and therefore none of the strong/weak
powering rules that make redstone hard to model. **Staying inside that subset
is what makes the circuit checkable before the game runs it**, and it was
chosen for that reason.

It has already paid for itself twice:

- It found that `zeros_ones`, with eight output bits, had rows long enough
  that the last two columns received strength 0 and their lamps could never
  light. The fix is a signal booster partway along each long row.
- It found two arms of the orientation rig overlapping each other.

---

## Two design decisions, and why

### There is no output bus

An earlier version ran all sixteen rows into five shared output buses, the way
a ROM with a decoder-driven address normally works. It had two defects that
only appear once you work out signal strengths, and both were found in game
rather than by the tests that existed at the time:

- Redstone dust loses one level per block and dies after fifteen. The buses
  were 117 blocks long, so the end readouts were unreachable from most rows.
- Any lamp within range of an injection point lights, not just the selected
  row's. Rows were 7 blocks apart, so one lever lit its neighbour's readout.

Driving each row's lamps from that row's own connections removes both: signal
travels three blocks instead of a hundred, and one lever lights exactly one
row. The propagation model exists so that class of mistake is caught in Python
from now on.

### There are no diodes at the intersections

Diodes in a diode-matrix ROM stop a powered output bus feeding backwards into
unselected rows. With no shared bus and lamps that emit no power of their own,
there is nothing to block, and the repeaters an earlier version placed at all
22 intersections were doing no work.

Removing them matters beyond tidiness. A repeater is the only block here whose
behaviour depends on orientation, and the rule is easy to get backwards — the
first version of this build had every one of them reversed, which produces a
circuit that looks entirely correct and does nothing. What encodes δ is the
presence or absence of a connection at each intersection, which is what a
read-only memory is: a connection matrix. Whether those connections must be
diodes depends on the output topology, and here they need not be.

Repeaters do still appear, as signal boosters, on rows long enough to need
them — `zeros_ones` gets one per row, parity gets none.

### The `facing` rule, for the record

> **facing** — "The direction from the output side to the input side of a
> repeater."  (Minecraft Wiki, *Block states*)

So signal travels **opposite** to `facing`: a repeater carrying signal south
is `facing=north`. `out/orient` demonstrates this with four arms, two of which
light; `test_romgeom.py` checks the same prediction under the propagation
model.

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| Pack not in `/datapack list` | Wrong `pack_format`; wrong `function`/`functions` directory; or copied into a world you are not in |
| `pack.mcmeta` one level too deep | `cp -r` into an existing folder. Want `datapacks/rom/pack.mcmeta` |
| `/function` not recognised | Cheats not enabled in that world |
| Lamps light for rows that should be dark | Two levers on at once |
| Signs missing | SNBT text format differs on your version. Harmless — labelling only |

A failed `setblock` prints an error for that one command; the rest continues.

---

## Repository layout

```
machines/parity.json       4 states, 4 symbols -> 16x5 ROM, 22 connections
machines/zeros_ones.json   9 states, 5 symbols -> 128x8 ROM, 72 connections
src/tm.py                  Reference simulator (the golden model)
src/rom.py                 delta -> ROM bit table (no geometry)
src/romgeom.py             ROM table -> blocks, plus the propagation model
src/emit.py                Structure -> datapack mcfunctions
src/build.py               CLI: rom, orient, smoketest, plan
src/test_*.py              Test suites
```

`rom.py` has no coordinates in it, so the encoding can be tested exhaustively;
`romgeom.py` has no notion of δ, so the layout can be checked against the table
independently. The CLI resolves machine paths against the repository root, so
it runs the same from the repo root or from inside `src/`.

### Changing machines

```bash
python3 src/build.py plan machines/zeros_ones.json
python3 src/build.py rom machines/zeros_ones.json --pack-format 61 \
        --out out/zo --namespace zo
```

Nothing is hand-tuned per machine: `zeros_ones.json` produces a 128 × 8 matrix
with 72 connections and 128 boosters from the same code path, and the
propagation model verifies all 128 rows. That is the uniformity claim in
practice — though at 513 blocks deep it is far harder to demonstrate than the
16-row version.

---

## Scope: what is and is not built

**Built:** the compiler, the reference simulator, the ROM encoder, the physical
connection matrix, the propagation model, and the test suites above.

**Not built:** the tape latch array, the address decoder, the phase sequencer,
and therefore the automated machine. The transition function is physically
realised and can be queried by hand; it does not yet step itself.

The open problem is sequencer phase duration, and it is a theoretical problem
rather than only an engineering one. Each phase must be long enough for
worst-case propagation to settle, and the obvious fix — lengthening repeater
delays until the machine behaves — would silently destroy the uniformity
claim, because a delay tuned against one tape length *is* a component that
bounds tape length. The phase duration has to be derived from the generated
circuit's decoder depth, which for a tree decoder grows as log₂(n).

What this construction demonstrates is that δ compiles to redstone uniformly.
What it does not demonstrate is a self-stepping machine.
