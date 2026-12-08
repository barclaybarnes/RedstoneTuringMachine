"""Physical layout for the delta-ROM: turn a RomTable into blocks.

Topology
--------
One strip per address row, entirely on a single level.

    row i      lever -- dust along +x at y = oy+1, z = oz + i*ZSTEP
    bit j      at x = col_x(j): a bridge square at z+1, a lamp at z+2
    set bit    bridge dust present -> lamp lights with the row
    clear bit  bridge square empty -> the gap never conducts, lamp dark

The whole build is levers, redstone dust, smooth stone and lamps. Nothing in
it has an orientation property, nothing is stacked, and no signal travels
more than thirteen blocks.

Why there are no repeaters
--------------------------
A diode matrix uses diodes to stop a powered output bus feeding backwards
into the rows that are not selected. This layout has no shared bus -- each
row drives its own lamps -- and a redstone lamp emits no power of its own, so
there is nothing for a diode to block. The repeaters an earlier version
placed at every set bit were doing no work.

Removing them matters for more than tidiness. A repeater is the only block
here whose behaviour depends on which way it was placed, and getting that
wrong produces a build that looks perfectly correct and does nothing at all.
Taking them out removes the last thing about this circuit that cannot be
checked before the game runs it.

What encodes delta is the presence or absence of the bridge square at each
(row, bit) intersection, which is exactly what a read-only memory is: a
connection matrix. Whether those connections need to be diodes depends on
the output topology, and here they do not.

Signal budget
-------------
A lever gives the dust beside it strength 15, and each further dust block
loses one. The row runs from x=1 to x=11 and the bridge costs one more step,
so the furthest lamp is reached at strength 4. With columns three apart
instead of two the last column arrived at strength 0 and that lamp could
never light. `test_romgeom.py` now simulates propagation and checks every
lamp rather than trusting this paragraph.

Coordinates are absolute. +x is east, +z is south, +y is up.
"""

from __future__ import annotations

from emit import Structure
from rom import RomTable

BASE = "minecraft:smooth_stone"
WIRE = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"

ZSTEP = 4     # z between rows: row, bridge, lamp, blank
XSTEP = 2     # x between output-bit columns -- see the signal budget above
COL_X0 = 3    # x of bit 0, leaving room for the lever and its label
BOOST_EVERY = 12   # insert a row repeater before dust can run out of strength

# A repeater's `facing` points from its OUTPUT side to its INPUT side, so
# signal travels the OPPOSITE way to `facing` (Minecraft Wiki, Block states:
# "The direction from the output side to the input side of a repeater").
# The rows carry signal east, so their boosters face west.
ROW_BOOST_FACING = "west"


def _repeater(facing: str, delay: int = 1) -> str:
    return f"minecraft:repeater[facing={facing},delay={delay}]"


def boost_positions(ox: int, row_end_x: int, columns: set[int]) -> list[int]:
    """x positions needing a signal booster on a row of this length.

    Dust dies after fifteen blocks. A booster goes in every BOOST_EVERY
    blocks, skipping any x that carries a bit column -- a repeater there
    would sit where the branch to the lamp has to tap the row.
    """
    out = []
    x = ox + BOOST_EVERY
    while x < row_end_x:
        while x in columns and x < row_end_x:
            x += 1
        if x < row_end_x:
            out.append(x)
        x += BOOST_EVERY
    return out


def _lever_on_floor(facing: str = "north") -> str:
    return f"minecraft:lever[face=floor,facing={facing},powered=false]"


def _sign(lines: list[str], rotation: int = 4) -> str:
    """An oak sign carrying up to four lines (1.21 SNBT shape).

    If the text format differs on another version the setblock fails for that
    one command and the build carries on. The signs are labelling, not
    circuitry -- nothing electrical depends on them.
    """
    msgs = (lines + ["", "", "", ""])[:4]
    body = ",".join(f"'\"{m}\"'" for m in msgs)
    return f"minecraft:oak_sign[rotation={rotation}]{{front_text:{{messages:[{body}]}}}}"


def col_x(ox: int, j: int) -> int:
    return ox + COL_X0 + j * XSTEP


def row_z(oz: int, i: int) -> int:
    return oz + i * ZSTEP


def emit_rom(
    rom: RomTable,
    origin: tuple[int, int, int] = (0, 64, 0),
    labels: bool = True,
) -> tuple[Structure, dict]:
    """Build the matrix. Returns the structure and a map of landmarks."""
    ox, oy, oz = origin
    s = Structure()

    n_rows, n_bits = len(rom.rows), rom.out_bits
    row_end_x = col_x(ox, n_bits - 1)

    inv_state = {v: k for k, v in rom.state_index.items()}
    inv_sym = {v: k for k, v in rom.symbol_index.items()}
    bit_names = (
        [f"S{k}" for k in range(rom.state_bits)]
        + [f"W{k}" for k in range(rom.symbol_bits)]
        + ["DIR"]
    )

    marks = {"levers": [], "lamps": {}, "bridges": 0, "boosters": 0}

    columns = {col_x(ox, j) for j in range(n_bits)}
    boosts = boost_positions(ox, row_end_x, columns)
    boost_set = set(boosts)

    for i, bits in enumerate(rom.rows):
        z = row_z(oz, i)

        # Row line: support, then dust from just east of the lever. Booster
        # positions are skipped rather than laid and overwritten, so the
        # collision check in the tests stays meaningful.
        for x in range(ox, row_end_x + 1):
            s.set(x, oy, z, BASE)
        for x in range(ox + 1, row_end_x + 1):
            if x not in boost_set:
                s.set(x, oy + 1, z, WIRE)

        # Signal boosters, only where the row is long enough to need them.
        for bx in boosts:
            s.set(bx, oy + 1, z, _repeater(ROW_BOOST_FACING))
            marks["boosters"] += 1

        s.set(ox, oy + 1, z, _lever_on_floor())
        marks["levers"].append((ox, oy + 1, z))

        if labels:
            st = inv_state.get(i >> rom.symbol_bits, "-")
            sy = inv_sym.get(i & ((1 << rom.symbol_bits) - 1), "-")
            s.set(ox - 2, oy, z, BASE)
            s.set(ox - 2, oy + 1, z, _sign([f"addr {i}", st, f"read {sy}"]))

        for j, bit in enumerate(bits):
            x = col_x(ox, j)
            s.set(x, oy, z + 1, BASE)
            s.set(x, oy, z + 2, BASE)
            if bit:
                # The connection. Present means 1; absent means 0.
                s.set(x, oy + 1, z + 1, WIRE)
                marks["bridges"] += 1
            # The lamp goes in either way: a dark lamp is part of the reading.
            s.set(x, oy + 1, z + 2, LAMP)
            marks["lamps"][(i, j)] = (x, oy + 1, z + 2)

    if labels:
        for j in range(n_bits):
            x = col_x(ox, j)
            s.set(x, oy, oz - 2, BASE)
            s.set(x, oy + 1, oz - 2, _sign([bit_names[j]]))

    marks["bounds"] = s.bounds()
    return s, marks


# --------------------------------------------------------------------------
# Propagation model
# --------------------------------------------------------------------------

def simulate(structure: Structure, lever_pos: tuple[int, int, int]) -> dict:
    """Work out which lamps light with one lever switched on.

    This is a faithful model of THIS circuit, not of redstone in general. It
    is only valid because the build was deliberately restricted to levers,
    dust, lamps and in-line repeaters on a single level: no torches, no
    vertical runs, and so none of the strong/weak powering rules that make
    redstone genuinely hard to model. Keeping the circuit inside that subset
    is what makes it checkable before the game ever runs it.

    Rules applied:
      * dust beside an active lever is at strength 15
      * dust takes strength-1 from any orthogonally adjacent dust, same level
      * a repeater whose input side sees strength >= 1 drives its output side
        to 15, and conducts in that one direction only
      * a lamp lights if any adjacent dust, or the output of an adjacent
        repeater, is at strength >= 1
    """
    blocks = structure.blocks
    dirs = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))

    # facing points output -> input, so signal travels the opposite way.
    facing_vec = {"north": (0, 0, -1), "south": (0, 0, 1),
                  "east": (1, 0, 0), "west": (-1, 0, 0)}

    repeaters = {}
    for p, b in blocks.items():
        if not b.startswith("minecraft:repeater"):
            continue
        f = b.split("facing=")[1].split(",")[0].split("]")[0]
        fv = facing_vec[f]
        inp = (p[0] + fv[0], p[1] + fv[1], p[2] + fv[2])
        out = (p[0] - fv[0], p[1] - fv[1], p[2] - fv[2])
        repeaters[p] = (inp, out)

    strength: dict[tuple[int, int, int], int] = {}

    def seed(pos, value):
        if blocks.get(pos) == WIRE and strength.get(pos, 0) < value:
            strength[pos] = value
            return True
        return False

    lx, ly, lz = lever_pos
    frontier = [p for d in dirs
                if seed(p := (lx + d[0], ly + d[1], lz + d[2]), 15)]

    # Relax dust, then fire any repeater whose input is now live, and repeat
    # until nothing changes. Repeaters make this iterative rather than a
    # single pass.
    fired: set = set()
    while True:
        while frontier:
            frontier.sort(key=lambda p: -strength[p])
            cur = frontier.pop(0)
            s_here = strength[cur]
            if s_here <= 1:
                continue
            for d in dirs:
                nxt = (cur[0] + d[0], cur[1] + d[1], cur[2] + d[2])
                if seed(nxt, s_here - 1):
                    frontier.append(nxt)

        progressed = False
        for rp, (inp, out) in repeaters.items():
            if rp in fired:
                continue
            if strength.get(inp, 0) >= 1:
                fired.add(rp)
                if seed(out, 15):
                    frontier.append(out)
                progressed = True
        if not progressed and not frontier:
            break

    lit = set()
    for p, b in blocks.items():
        if b != LAMP:
            continue
        for d in dirs + ((0, 1, 0), (0, -1, 0)):
            nb = (p[0] + d[0], p[1] + d[1], p[2] + d[2])
            if strength.get(nb, 0) >= 1:
                lit.add(p)
                break
            # A repeater pointing into the lamp powers it directly.
            if nb in repeaters and repeaters[nb][1] == p and nb in fired:
                lit.add(p)
                break
    return {"strength": strength, "lit": lit, "fired": fired}


def orient_test(origin: tuple[int, int, int] = (0, 64, 0)) -> tuple[Structure, dict]:
    """A rig demonstrating the repeater `facing` rule.

    Four arms, each lever - dust - repeater - dust - lamp. Two run south and
    two run east; within each pair one repeater faces along the direction of
    travel and the other faces back along it.

    Per the Minecraft Wiki block-states table, `facing` is "the direction
    from the output side to the input side of a repeater", so signal travels
    OPPOSITE to `facing`. The arms that light are the ones whose repeater
    faces back the way the signal came: south travel wants facing=north,
    east travel wants facing=west.

    Returns the structure and a landmark map naming which lamps are
    predicted to light, so the prediction is checked by the test suite and
    not only by eye in game.
    """
    ox, oy, oz = origin
    s = Structure()

    # Each arm is seven cells long, so arms running along the same axis are
    # offset on the other axis. Spacing them all along x collides the
    # east-running pair, which the propagation test duly caught.
    arms = [
        ("south faces north", (0, 0), (0, 1), "north", True),
        ("south faces south", (4, 0), (0, 1), "south", False),
        ("east faces west", (8, 0), (1, 0), "west", True),
        ("east faces east", (8, 4), (1, 0), "east", False),
    ]
    expected_lit, levers = {}, []

    for label, (sx0, sz0), (dx, dz), facing, should_light in arms:
        bx, bz = ox + sx0, oz + sz0

        def cell(k, bx=bx, bz=bz, dx=dx, dz=dz):
            return (bx + dx * k, oy + 1, bz + dz * k)

        def put(k, block):
            x, y, z = cell(k)
            s.set(x, oy, z, BASE)
            s.set(x, y, z, block)

        put(0, _lever_on_floor())
        put(1, WIRE)
        put(2, WIRE)
        put(3, _repeater(facing))
        put(4, WIRE)
        put(5, WIRE)
        put(6, LAMP)
        levers.append(cell(0))

        s.set(bx, oy, bz - 2, BASE)
        s.set(bx, oy + 1, bz - 2,
              _sign(label.split() + ["LIGHTS" if should_light else "dark"]))

        if should_light:
            expected_lit[label] = cell(6)

    return s, {"expected_lit": expected_lit, "levers": levers, "bounds": s.bounds()}
