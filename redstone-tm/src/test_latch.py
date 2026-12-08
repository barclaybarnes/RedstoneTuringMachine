"""Tests for the RS latch. Run: python3 src/test_latch.py

A latch is the first circuit in this project with state, so it cannot be
checked by asking for one settled answer. It is driven as a sequence and
each step continues from the torch state the previous one ended in -- the
same thing that happens in the world when you flip a lever and let go.

What has to hold:
  * exactly one torch lit at a time -- two lit means the loops are shorted
  * SET flips the bit to 1, RESET to 0
  * the bit survives the input going away; that is the whole point
  * nothing oscillates

Each of these corresponds to a bug the simulator caught during the build:
feedback lanes merging diagonally between levels, a loop longer than dust
can carry, and the two staircases sharing an x lane.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from latch import emit_latch  # noqa: E402
from rsim import Circuit, NonConvergent  # noqa: E402

failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<48} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


s, m = emit_latch(origin=(0, 64, 0))
(x1, y1, z1), (x2, y2, z2) = m["bounds"]
print(f"latch: {len(s.blocks)} blocks, {x2-x1+1} x {y2-y1+1} x {z2-z1+1}")

c = Circuit(s.blocks)
A, B, LAMP = m["torch_a"], m["torch_b"], m["lamp"]
SET, RESET = m["levers"]["set"], m["levers"]["reset"]

# Drive it: start, set, release, hold, reset, release, hold, set, release.
script = [
    ("initial", set(), None),
    ("SET", {SET}, 1),
    ("release", set(), 1),
    ("hold", set(), 1),
    ("RESET", {RESET}, 0),
    ("release", set(), 0),
    ("hold", set(), 0),
    ("SET again", {SET}, 1),
    ("release", set(), 1),
]

state = {A}
trace, bad_bits, both_lit = [], [], []
try:
    for label, levers, want_bit in script:
        res = c.solve(levers, initial_lit=state)
        state = res["lit_torches"]
        bit = int(LAMP in res["lamps"])
        trace.append((label, bit))
        if want_bit is not None and bit != want_bit:
            bad_bits.append((label, bit, want_bit))
        if (A in state) == (B in state):
            both_lit.append(label)
    oscillated = None
except NonConvergent as e:
    oscillated = str(e)

check("the circuit never oscillates", oscillated, None)
check("exactly one torch lit at every step", both_lit, [])
check("every step gives the expected bit", bad_bits, [])

if oscillated is None:
    print("\n  sequence: " + "  ".join(f"{lab}={b}" for lab, b in trace))
    # The claim that makes it memory rather than a wire: the bit after
    # "release" equals the bit while the input was held.
    held = [trace[i][1] == trace[i - 1][1]
            for i, (lab, _) in enumerate(trace) if lab in ("release", "hold")]
    check("the bit survives the input being released", all(held), True)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all latch tests passed")
