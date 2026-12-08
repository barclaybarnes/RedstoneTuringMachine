"""Tests for the integrated decoder + ROM. Run: python3 src/test_integrated.py

End to end: set a binary address on four levers, read the transition off
five lamps. This is the strongest check in the project, because it exercises
every part at once -- rails, complement inverters, kill lines, output
inverters, the bridge into the ROM, and the ROM's own connection matrix --
against the transition function the machine was defined with.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import decoder as dec  # noqa: E402
import romgeom as rg  # noqa: E402
from integrated import emit_integrated  # noqa: E402
from rom import build_rom  # noqa: E402
from rsim import Circuit, NonConvergent  # noqa: E402
from tm import Machine  # noqa: E402

HERE = Path(__file__).parent.parent
failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<48} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


check("decoder and ROM share a row pitch", dec.ZSTEP, rg.ZSTEP)

m = Machine.from_json(HERE / "machines" / "parity.json")
rom = build_rom(m)
s, marks = emit_integrated(rom, origin=(0, 64, 0))
(x1, y1, z1), (x2, y2, z2) = marks["bounds"]
print(f"\nintegrated: {len(s.blocks)} blocks, "
      f"{x2-x1+1} x {y2-y1+1} x {z2-z1+1}")

check("four address levers replace sixteen", len(marks["levers"]), rom.addr_bits)
check("no levers left on the ROM rows",
      sum(1 for b in s.blocks.values() if b.startswith("minecraft:lever")),
      rom.addr_bits)
check("connections still match the ROM table", marks["connections"], rom.set_bits())

c = Circuit(s.blocks)
levers = marks["levers"]
wrong, osc = [], []
for addr in range(len(rom.rows)):
    on = {levers[b] for b in range(rom.addr_bits) if (addr >> b) & 1}
    try:
        res = c.solve(on)
    except NonConvergent:
        osc.append(addr)
        continue
    got = tuple(1 if marks["rom_lamps"][(addr, j)] in res["lamps"] else 0
                for j in range(rom.out_bits))
    if got != rom.rows[addr]:
        wrong.append((addr, got, rom.rows[addr]))

check("no address makes the circuit oscillate", osc, [])
check(f"all {len(rom.rows)} addresses give the right transition", wrong[:3], [])

# The point of the whole exercise: inputs scale logarithmically in rows.
check("address inputs are log2 of the row count",
      1 << len(marks["levers"]), len(rom.rows))

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all integration tests passed")
