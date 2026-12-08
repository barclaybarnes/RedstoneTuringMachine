"""A binary address decoder in redstone, generated for any address width.

n address levers in, 2^n output lines out, exactly one live for any setting.
This is the part that makes the project's central claim concrete: a binary
address plus a decoder is what turns n tape cells into ceil(log2 n) bits of
head position, and it is the decoder's DEPTH, not its width, that grows
logarithmically.

Construction
------------
Output k is live when the address equals k. Written as a kill line:

    row_k = NOT( OR over i of "bit i does not match k" )

Any mismatching bit pulls row k's kill line high and its output inverter
goes dark. Only the row whose every bit matches has a dead kill line, and
therefore a lit output. That needs both polarities of every address bit, so
the decoder starts by building n inverters for the complement rails.

Geometry
--------
    y = oy+4   address rails, running south; support at oy+3
    y = oy+1   kill lines, running east;      support at oy
    tap        repeater off a rail, then a staircase descending NORTHWARD
               over three blocks of z into the kill line

The descent runs north rather than east for a specific reason. An earlier
version climbed eastward from the rails up to kill lines above them, and
every step was capped by the kill line's own support block -- dust only
changes level when the space above the lower cell is clear, so nothing
conducted and all 2^n outputs stayed lit. Descending across z keeps the
intermediate supports off the kill line's row entirely.

The tap repeaters are what keep the rails independent: without them a kill
line pulled high by one rail would feed straight back down every other rail
feeding it. Rails are long enough to need signal boosters, placed at z values
no row occupies.

Every address is checked with `rsim` before any of this is built.
"""

from __future__ import annotations

from emit import Structure

BASE = "minecraft:smooth_stone"
WIRE = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"
TORCH = "minecraft:redstone_torch"

KILL_DY = 1         # kill lines sit here above the origin
RAIL_DY = 4         # rails three levels above the kill lines
RAIL_SPACING = 6    # x between rails; a tap occupies rail_x+1 and rail_x+2
ZSTEP = 4           # z between rows; matches the ROM so the two align
TAP_DZ = 3          # tap enters the rail this far south of its kill line
BOOST_EVERY = 12
KILL_BOOST_EVERY = 10   # kill lines are long too, and all flow east


def _lever() -> str:
    return "minecraft:lever[face=floor,facing=north,powered=false]"


def _rep(facing: str) -> str:
    return f"minecraft:repeater[facing={facing},delay=1]"


def rail_x(ox: int, bit: int, polarity: int) -> int:
    return ox + RAIL_SPACING * (2 * bit + polarity)


def row_z(oz: int, k: int) -> int:
    return oz + ZSTEP * k


def emit_decoder(n_bits: int, origin=(0, 64, 0)) -> tuple[Structure, dict]:
    ox, oy, oz = origin
    s = Structure()
    n_rows = 1 << n_bits

    ky, ry = oy + KILL_DY, oy + RAIL_DY
    rails = {(b, p): rail_x(ox, b, p) for b in range(n_bits) for p in (0, 1)}
    kill_end = max(rails.values()) + 4
    rail_z1 = row_z(oz, n_rows - 1) + TAP_DZ + 1
    inv_z = oz - 8                     # complement inverters live up here
    rail_z0 = inv_z - 4

    marks = {"levers": [], "outputs": {}, "taps": 0, "boosters": 0}
    tap_zs = {row_z(oz, k) + TAP_DZ for k in range(n_rows)}

    def booster_zs(start_z: int, end_z: int) -> set:
        """Where a rail starting at start_z needs repeaters.

        Spacing is measured from each rail's own start: the true rails begin
        at the lever and the complement rails only after their inverter, so a
        single global spacing leaves one of them dead long before its first
        booster. A booster may not sit on a tap z -- a repeater there would
        break the branch off the rail.
        """
        out, z = set(), start_z + BOOST_EVERY
        while z <= end_z:
            cand = z
            while cand in tap_zs or cand in out:
                cand += 1
            if cand > end_z:
                break
            out.add(cand)
            z = cand + BOOST_EVERY
        return out

    true_start = rail_z0 + 1
    comp_start = inv_z + 2
    boosts = {}
    for b in range(n_bits):
        boosts[rails[(b, 0)]] = booster_zs(true_start, rail_z1)
        boosts[rails[(b, 1)]] = booster_zs(comp_start, rail_z1)

    # ---- address levers and true rails -----------------------------------
    for b in range(n_bits):
        x = rails[(b, 0)]
        s.set(x, ry - 1, rail_z0, BASE)
        s.set(x, ry, rail_z0, _lever())
        marks["levers"].append((x, ry, rail_z0))
        for z in range(rail_z0 + 1, rail_z1 + 1):
            s.set(x, ry - 1, z, BASE)
            s.set(x, ry, z, _rep("north") if z in boosts[x] else WIRE)

    # ---- complement rails: one inverter per bit --------------------------
    for b in range(n_bits):
        tx, fx = rails[(b, 0)], rails[(b, 1)]
        # Run east from the true rail at the inverter row.
        for x in range(tx + 1, fx - 1):
            s.set(x, ry - 1, inv_z, BASE)
            s.set(x, ry, inv_z, WIRE)
        s.set(fx - 1, ry - 1, inv_z, BASE)
        s.set(fx - 1, ry, inv_z, _rep("west"))        # carries east
        s.set(fx, ry - 1, inv_z, BASE)
        s.set(fx, ry, inv_z, BASE)                    # torch support
        s.set(fx, ry + 1, inv_z, TORCH)
        # The torch output is a level high; step it back down to rail level
        # going south, then run the complement rail the length of the build.
        s.set(fx, ry, inv_z + 1, BASE)
        s.set(fx, ry + 1, inv_z + 1, WIRE)
        s.set(fx, ry - 1, inv_z + 2, BASE)
        s.set(fx, ry, inv_z + 2, WIRE)
        for z in range(inv_z + 3, rail_z1 + 1):
            s.set(fx, ry - 1, z, BASE)
            s.set(fx, ry, z, _rep("north") if z in boosts[fx] else WIRE)

    marks["boosters"] = sum(len(v) for v in boosts.values())
    marks["kill_boosters"] = 0  # filled in below

    # ---- kill lines, taps, and output inverters --------------------------
    # Taps join the kill line two blocks east of their rail; a booster may
    # not sit on one of those squares.
    tap_join_xs = {x + 2 for x in rails.values()}
    kill_boosts, bx = set(), ox + KILL_BOOST_EVERY
    while bx < kill_end:
        cand = bx
        while cand in tap_join_xs or cand in kill_boosts:
            cand += 1
        if cand >= kill_end:
            break
        kill_boosts.add(cand)
        bx = cand + KILL_BOOST_EVERY

    for k in range(n_rows):
        z = row_z(oz, k)
        for x in range(ox, kill_end + 1):
            s.set(x, ky - 1, z, BASE)
            # Signal on a kill line only ever travels east, toward the output
            # inverter, so one-way boosters are safe here. Without them a tap
            # at the western end dies long before it reaches the inverter --
            # which left only the highest address bit able to discriminate.
            s.set(x, ky, z, _rep("west") if x in kill_boosts else WIRE)

        for b in range(n_bits):
            # Row k wants bit b == (k >> b) & 1, and is killed when the bit
            # does NOT match. Wanting a 1 means the complement rail is the
            # one that signals a mismatch; wanting a 0 means the true rail
            # does. So the polarity tapped equals the bit wanted.
            want = (k >> b) & 1
            x = rails[(b, want)]
            tz = z + TAP_DZ
            s.set(x + 1, ry - 1, tz, BASE)
            s.set(x + 1, ry, tz, _rep("west"))        # carries east off the rail
            s.set(x + 2, ry - 1, tz, BASE)
            s.set(x + 2, ry, tz, WIRE)
            # Descend north: three steps land on the kill line.
            for step in range(1, 4):
                s.set(x + 2, ry - 1 - step, tz - step, BASE)
                s.set(x + 2, ry - step, tz - step, WIRE)
            marks["taps"] += 1

        e = kill_end
        s.set(e + 1, ky - 1, z, BASE)
        s.set(e + 1, ky, z, _rep("west"))             # carries east
        s.set(e + 2, ky - 1, z, BASE)
        s.set(e + 2, ky, z, BASE)                     # torch support
        s.set(e + 2, ky + 1, z, TORCH)
        s.set(e + 3, ky + 1, z, LAMP)
        marks["outputs"][k] = (e + 3, ky + 1, z)

    marks["kill_boosters"] = len(kill_boosts) * n_rows
    marks["bounds"] = s.bounds()
    return s, marks
