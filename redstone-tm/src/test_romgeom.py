"""Tests for the emitted ROM geometry. Run: python3 src/test_romgeom.py

Two layers of checking.

Structural: the block set is the one the ROM table calls for -- a connection
where delta has a 1, none where it has a 0, a lamp for every bit either way,
nothing overwriting anything else.

Behavioural: a propagation model switches on each lever in turn and works out
which lamps light, then compares that against the ROM table. This is the
check that matters. The two defects in earlier versions of this layout -- an
output bus longer than redstone can carry, and readouts close enough to light
from a neighbouring row -- were both invisible to structural tests and both
would have been caught instantly here.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import romgeom  # noqa: E402
from emit import Structure  # noqa: E402
from rom import build_rom  # noqa: E402
from romgeom import BASE, LAMP, WIRE, col_x, emit_rom, row_z, simulate  # noqa: E402
from tm import Machine  # noqa: E402

HERE = Path(__file__).parent.parent
failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<50} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


class CollisionStructure(Structure):
    def __init__(self):
        super().__init__()
        self.conflicts = []

    def set(self, x, y, z, block):
        prev = self.blocks.get((x, y, z))
        if prev is not None and prev != block:
            self.conflicts.append(((x, y, z), prev, block))
        super().set(x, y, z, block)


def count_collisions(rom, origin):
    tracker = CollisionStructure()
    real = romgeom.Structure
    romgeom.Structure = lambda: tracker
    try:
        romgeom.emit_rom(rom, origin=origin)
    finally:
        romgeom.Structure = real
    return tracker.conflicts


ORIGIN = (0, 64, 0)
ox, oy, oz = ORIGIN

for name in ("parity", "zeros_ones"):
    m = Machine.from_json(HERE / "machines" / f"{name}.json")
    rom = build_rom(m)
    s, marks = emit_rom(rom, origin=ORIGIN)
    (x1, y1, z1), (x2, y2, z2) = marks["bounds"]
    print(f"\n{name}: {len(s.blocks)} blocks, {marks['bridges']} connections, "
          f"{x2-x1+1} x {y2-y1+1} x {z2-z1+1}")

    # ---------------- structural ----------------
    levers = [p for p, b in s.blocks.items() if b.startswith("minecraft:lever")]
    lamps = [p for p, b in s.blocks.items() if b == LAMP]
    reps = [p for p, b in s.blocks.items() if "repeater" in b]

    check("one lever per address row", len(levers), len(rom.rows))
    check("a lamp for every bit, set or clear",
          len(lamps), len(rom.rows) * rom.out_bits)
    check("one connection per set bit", marks["bridges"], rom.set_bits())
    check("boosters only where a row needs them", len(reps), marks["boosters"])
    check("no conflicting block placements", count_collisions(rom, ORIGIN)[:3], [])

    bad = [(x, y, z) for (x, y, z), b in s.blocks.items()
           if b == WIRE and s.blocks.get((x, y - 1, z)) != BASE]
    check("every dust segment has support", bad[:3], [])

    wrong = []
    for i, bits in enumerate(rom.rows):
        z = row_z(oz, i)
        for j, bit in enumerate(bits):
            x = col_x(ox, j)
            has_bridge = s.blocks.get((x, oy + 1, z + 1)) == WIRE
            has_lamp = s.blocks.get((x, oy + 1, z + 2)) == LAMP
            if has_bridge != bool(bit) or not has_lamp:
                wrong.append((i, j, bit))
    check("connection/lamp matches every ROM bit", wrong[:4], [])

    # ---------------- behavioural ----------------
    # Switch on each lever in turn; the set of lit lamps must be exactly the
    # set of lamps belonging to that row's 1 bits. Nothing from any other row.
    mismatches = []
    weakest = 99
    for i, bits in enumerate(rom.rows):
        lever = (ox, oy + 1, row_z(oz, i))
        res = simulate(s, lever)
        expected = {marks["lamps"][(i, j)] for j, b in enumerate(bits) if b}
        if res["lit"] != expected:
            spurious = res["lit"] - expected
            missing = expected - res["lit"]
            mismatches.append((i, sorted(missing)[:2], sorted(spurious)[:2]))
        # Track the weakest signal reaching any lamp that should be lit.
        for j, b in enumerate(bits):
            if not b:
                continue
            bridge = (col_x(ox, j), oy + 1, row_z(oz, i) + 1)
            weakest = min(weakest, res["strength"].get(bridge, 0))

    check(f"each of {len(rom.rows)} levers lights exactly its own 1 bits",
          mismatches[:3], [])
    check("weakest signal reaching a lit lamp is >= 1", weakest >= 1, True)
    print(f"        (weakest signal at any lit lamp: {weakest})")

    # With every lever off nothing may be lit.
    dark = simulate(s, (ox, oy + 1, row_z(oz, 0) - 1000))  # a lever nowhere
    check("no lamp lights with no lever on", len(dark["lit"]), 0)


# ---------------- orientation rig ----------------
# The rig encodes a claim about repeater `facing`. Check the claim holds
# under the same propagation model the matrix is verified with.
from romgeom import orient_test  # noqa: E402

og, om = orient_test(ORIGIN)
lit = set()
for lv in om["levers"]:
    lit |= simulate(og, lv)["lit"]
print(f"\norient rig: {len(og.blocks)} blocks")
check("exactly the predicted arms light", sorted(lit), sorted(om["expected_lit"].values()))
check("two arms light, two stay dark", len(om["expected_lit"]), 2)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all geometry tests passed")
