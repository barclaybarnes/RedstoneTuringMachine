"""Tests for the address decoder. Run: python3 src/test_decoder.py

The decoder is the first part of this project with real logic in it -- both
polarities of every address bit, a kill line per output, and an inverter on
each. There is no way to eyeball whether 3596 blocks implement a 4-to-16
decode, so every address is simulated and checked.

Each of these checks corresponds to a bug that was actually hit while
building it:

  * all outputs lit regardless of address  -- staircases climbing beneath the
    kill line's own support blocks, which caps dust and blocks the climb
  * outputs inverted                       -- tap polarity: a row wanting
    bit=1 is killed by the complement rail, not the true one
  * only the highest bit discriminating    -- the kill line decaying to zero
    before reaching its output inverter
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from decoder import emit_decoder  # noqa: E402
from rsim import Circuit, NonConvergent  # noqa: E402

failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<48} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


for n in (2, 3, 4):
    s, m = emit_decoder(n, origin=(0, 64, 0))
    c = Circuit(s.blocks)
    levers = m["levers"]
    (x1, y1, z1), (x2, y2, z2) = m["bounds"]
    print(f"\n{n}-bit decoder: {len(s.blocks)} blocks, {m['taps']} taps, "
          f"{x2-x1+1} x {y2-y1+1} x {z2-z1+1}")

    check("one lever per address bit", len(levers), n)
    check("one output per address", len(m["outputs"]), 1 << n)
    check("taps = bits x rows", m["taps"], n * (1 << n))

    wrong, osc = [], []
    for addr in range(1 << n):
        on = {levers[b] for b in range(n) if (addr >> b) & 1}
        try:
            r = c.solve(on)
        except NonConvergent:
            osc.append(addr)
            continue
        lit = {k for k, p in m["outputs"].items() if p in r["lamps"]}
        if lit != {addr}:
            wrong.append((addr, sorted(lit)))

    check("no address makes the circuit oscillate", osc, [])
    check(f"all {1 << n} addresses select exactly one output", wrong[:3], [])

    # Depth, not width, is the thing that grows logarithmically -- the claim
    # the whole project rests on. Rows scale as 2^n; taps per row scale as n.
    check("taps per row equal the address width", m["taps"] // (1 << n), n)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all decoder tests passed")
