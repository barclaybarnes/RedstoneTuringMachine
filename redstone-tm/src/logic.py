"""Logic primitives: inverter and two-input AND.

Redstone gives OR for free -- join two dust lines and the result is high if
either is. Everything else needs inversion, which means torches.

    NOT p        repeater drives a block; a torch on top is lit unless the
                 block is powered

    p AND q      NOT( NOT p  OR  NOT q )

    three torches: one per input, one on the joined line

The AND is what a read port needs. A tape cell's value only reaches the
output bus when that cell is the one addressed, which is exactly
value AND select.

Levels: each inversion moves the signal up one level, because a torch sits
on top of the block the repeater powers. The AND therefore comes out two
levels above its inputs. Callers need to know that -- `and_gate` returns the
output cell so it can be wired without assuming.
"""

from __future__ import annotations

from emit import Structure

BASE = "minecraft:smooth_stone"
WIRE = "minecraft:redstone_wire"
TORCH = "minecraft:redstone_torch"


def _rep(facing: str) -> str:
    return f"minecraft:repeater[facing={facing},delay=1]"


def inverter(s: Structure, x: int, y: int, z: int) -> tuple[int, int, int]:
    """Repeater at (x,y,z) carrying east into a block with a torch on top.

    The caller feeds dust into (x-1, y, z). Returns the cell holding the
    inverted signal, one level up and one block east of the torch.
    """
    s.set(x, y - 1, z, BASE)
    s.set(x, y, z, _rep("west"))          # carries east
    s.set(x + 1, y - 1, z, BASE)
    s.set(x + 1, y, z, BASE)              # the torch's support
    s.set(x + 1, y + 1, z, TORCH)
    s.set(x + 2, y, z, BASE)
    s.set(x + 2, y + 1, z, WIRE)
    return (x + 2, y + 1, z)


def and_gate(s: Structure, x: int, y: int, z_p: int, z_q: int) -> tuple[int, int, int]:
    """AND of two dust lines arriving at (x-1, y, z_p) and (x-1, y, z_q).

    Inverts each input, joins the two results onto one line (an OR), then
    inverts that. Returns the output cell, two levels above the inputs.
    """
    if abs(z_p - z_q) < 2:
        raise ValueError("AND inputs need at least two blocks of z between them")

    out_p = inverter(s, x, y, z_p)
    out_q = inverter(s, x, y, z_q)

    # Join the two inverted signals: a plain dust line between them is an OR.
    jy = out_p[1]
    jx = max(out_p[0], out_q[0])
    lo, hi = min(z_p, z_q), max(z_p, z_q)
    for zz in range(lo, hi + 1):
        s.set(jx, jy - 1, zz, BASE)
        s.set(jx, jy, zz, WIRE)
    for (ox_, _, oz_) in (out_p, out_q):
        for xx in range(ox_, jx + 1):
            s.set(xx, jy - 1, oz_, BASE)
            s.set(xx, jy, oz_, WIRE)

    # Invert the join. Its output is the AND, two levels above the inputs.
    mid = (lo + hi) // 2
    for xx in range(jx, jx + 2):
        s.set(xx, jy - 1, mid, BASE)
        s.set(xx, jy, mid, WIRE)
    return inverter(s, jx + 2, jy, mid)
