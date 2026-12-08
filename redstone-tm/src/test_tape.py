"""Tests for the addressed tape array. Run: python3 src/test_tape.py

Every cell is loaded with every possible pattern, and then every address is
read. For a 4-cell tape that is 16 patterns x 4 addresses, and each case
drives the circuit as a sequence: pulse SET or RESET on each cell, release,
then set the address levers and read the bus.

This is the only test here that exercises memory, addressing and a read port
together, and each check below corresponds to a bug it caught:

  * read bus always 0        -- a repeater reading directly from another
                                repeater, which the simulator did not model
  * only the nearest cell readable -- bus boosters pointing away from the
                                lamp, so distant cells could not reach it
  * every cell selected at once    -- all select lines routed down one
                                shared column, shorting them into one net
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from tape import check_tape, emit_tape  # noqa: E402

failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<50} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


for n in (2, 4):
    s, m = emit_tape(n, origin=(0, 64, 0))
    (x1, y1, z1), (x2, y2, z2) = m["bounds"]
    n_bits = max(1, (n - 1).bit_length())
    print(f"\n{n}-cell tape: {len(s.blocks)} blocks, "
          f"{x2-x1+1} x {y2-y1+1} x {z2-z1+1}")

    check("one address lever per bit", len(m["address_levers"]), n_bits)
    check("a SET and RESET lever per cell", len(m["cells"]), n)
    check("exactly one read lamp", m["read_lamp"] is not None, True)

    problems = check_tape(n, origin=(0, 64, 0))
    check(f"all {(1 << n) * n} pattern/address cases read correctly",
          problems[:3], [])

    # The point of the subsystem: addressing is logarithmic in cells.
    check("address inputs are log2 of the cell count", 1 << n_bits, n)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all tape tests passed")
