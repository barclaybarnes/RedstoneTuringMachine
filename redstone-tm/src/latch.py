"""An RS latch in redstone: one bit of memory.

Everything else in this project is combinational -- outputs follow the
levers and nothing is remembered. A tape needs cells that hold a value after
whatever wrote it has gone, and that means feedback.

The latch is two torches wired to hold each other off. Exactly one is lit at
any time, and which one is the stored bit. A pulse on SET powers torch A's
support, forcing A out and letting B light; B's output then keeps A's
support powered after the pulse ends. RESET is the mirror image.

    stored bit = torch B lit

Two things make this harder to lay out than it looks, and simulation found
both rather than reasoning:

  * The two feedback loops must never come within one block of each other
    on any axis, INCLUDING diagonally between levels. Redstone dust connects
    to dust one level up or down in an adjacent column, so a lane running
    beneath the other loop's output silently merges with it, and then
    neither torch ever holds the other down. The two lanes here sit two
    levels apart, which makes a diagonal connection geometrically
    impossible.
  * The loop is longer than fifteen blocks, so without a booster partway the
    feedback arrives at strength zero and the latch never holds.

A latch is also the first circuit here whose behaviour depends on its
history, so `rsim.solve` must be given the previous torch state to continue
from. The tests drive it as a sequence -- set, release, reset, release --
rather than asking for one settled answer.
"""

from __future__ import annotations

from emit import Structure

BASE = "minecraft:smooth_stone"
WIRE = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"
TORCH = "minecraft:redstone_torch"


def _rep(facing: str) -> str:
    return f"minecraft:repeater[facing={facing},delay=1]"


def _lever() -> str:
    return "minecraft:lever[face=floor,facing=north,powered=false]"


def _line(s: Structure, y: int, pts, skip=()) -> None:
    """Dust with support along an axis-aligned polyline of (x, z) points."""
    for (x1, z1), (x2, z2) in zip(pts, pts[1:]):
        if x1 == x2:
            step = 1 if z2 >= z1 else -1
            cells = [(x1, z) for z in range(z1, z2 + step, step)]
        elif z1 == z2:
            step = 1 if x2 >= x1 else -1
            cells = [(x, z1) for x in range(x1, x2 + step, step)]
        else:
            raise ValueError("polyline segments must be axis-aligned")
        for (x, z) in cells:
            s.set(x, y - 1, z, BASE)
            if (x, y, z) not in skip:
                s.set(x, y, z, WIRE)


def _stair(s: Structure, x: int, y0: int, z0: int, dz: int, levels: int):
    """Step dust down `levels` from (x, y0, z0), moving dz of z per level."""
    z, y = z0, y0
    for _ in range(levels):
        z += dz
        y -= 1
        s.set(x, y - 1, z, BASE)
        s.set(x, y, z, WIRE)
    return (x, y, z)


def emit_latch(origin=(0, 64, 0), with_lamp: bool = True,
               with_levers: bool = True) -> tuple[Structure, dict]:
    """One RS latch. Returns the structure and its landmark positions."""
    ox, oy, oz = origin
    s = Structure()
    ty = oy + 5           # torch level
    sup_y = ty - 1        # the torches' support blocks
    a_lane = oy + 1       # A's feedback lane
    b_lane = oy + 3       # B's, two levels above A's

    a_z, b_z = oz, oz + 6
    torch_a, torch_b = (ox, ty, a_z), (ox, ty, b_z)

    for tz in (a_z, b_z):
        s.set(ox, sup_y, tz, BASE)
        s.set(ox, sup_y - 1, tz, BASE)
        s.set(ox - 1, sup_y - 1, tz, BASE)
        s.set(ox - 1, sup_y, tz, _rep("west"))      # carries east into support
    s.set(*torch_a, TORCH)
    s.set(*torch_b, TORCH)

    # --- A: down to the lower lane, south past B, round and back up ------
    s.set(ox + 1, sup_y, a_z, BASE)
    s.set(ox + 1, ty, a_z, WIRE)
    _, _, za = _stair(s, ox + 1, ty, a_z, +1, ty - a_lane)
    boost_a = (ox + 1, a_lane, za + 4)
    _line(s, a_lane, [(ox + 1, za), (ox + 1, b_z + 5), (ox - 2, b_z + 5)],
          skip={boost_a})
    s.set(*boost_a, _rep("north"))                  # carries south
    y, z = a_lane, b_z + 5
    while y < sup_y:                                # climb toward B's repeater
        y, z = y + 1, z - 1
        s.set(ox - 2, y - 1, z, BASE)
        s.set(ox - 2, y, z, WIRE)
    _line(s, sup_y, [(ox - 2, z), (ox - 2, b_z)])   # close the last gap

    # --- B: on the upper lane, north past A, round and back down ---------
    # B runs two blocks further east before descending. Sharing A's x lane
    # put B's lane squarely on top of A's staircase, shorting the two loops
    # into one net -- the failure that made RESET oscillate.
    for dx in (1, 2, 3):
        s.set(ox + dx, sup_y, b_z, BASE)
        s.set(ox + dx, ty, b_z, WIRE)
    _, _, zb = _stair(s, ox + 3, ty, b_z, -1, ty - b_lane)
    boost_b = (ox + 3, b_lane, zb - 4)
    _line(s, b_lane, [(ox + 3, zb), (ox + 3, a_z - 5), (ox - 2, a_z - 5)],
          skip={boost_b})
    s.set(*boost_b, _rep("south"))                  # carries north
    y, z = b_lane, a_z - 5
    while y < sup_y:                                # climb toward A's repeater
        y, z = y + 1, z + 1
        s.set(ox - 2, y - 1, z, BASE)
        s.set(ox - 2, y, z, WIRE)
    _line(s, sup_y, [(ox - 2, z), (ox - 2, a_z)])   # close the last gap

    marks = {"torch_a": torch_a, "torch_b": torch_b, "levers": {}}

    if with_levers:
        for name, tz in (("set", a_z), ("reset", b_z)):
            lx = ox - 7
            s.set(lx, sup_y - 1, tz, BASE)
            s.set(lx, sup_y, tz, _lever())
            _line(s, sup_y, [(lx + 1, tz), (ox - 4, tz)])
            s.set(ox - 3, sup_y - 1, tz, BASE)
            s.set(ox - 3, sup_y, tz, _rep("west"))
            marks["levers"][name] = (lx, sup_y, tz)

    if with_lamp:
        s.set(ox, ty, b_z + 1, LAMP)                # only torch B reaches it
        marks["lamp"] = (ox, ty, b_z + 1)

    marks["bounds"] = s.bounds()
    return s, marks
