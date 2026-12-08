"""An addressed tape array: latches for cells, a decoder to pick one.

This is the subsystem the proposal called addressed memory, and the reason
head position costs ceil(log2 n) bits rather than n wires.

    address levers -> [ decoder ] -> one select line per cell
                                          |
    cell i = [ latch ]  --value-->  [ AND ] --+
                                               |
                             all AND outputs --+--> read bus -> lamp

Only the addressed cell's AND can pass, so the read bus carries the value of
whichever cell the address names. Because exactly one select line is ever
high, joining the AND outputs is a plain OR -- a dust line.

Each cell has its own SET and RESET levers, which is how the tape is loaded
by hand. Writing from the ROM's output would need the write path gated the
same way the read path is; that is not built.

Layout notes
------------
Cells are spaced far apart in z because a latch is seventeen blocks deep and
its two feedback loops must not come near anything. The decoder's rows are
four apart, so each select line is routed from its decoder row out to its
cell, with boosters -- the runs are well past the fifteen blocks dust
carries.
"""

from __future__ import annotations

import decoder as dec
from emit import Structure
from latch import emit_latch
from logic import and_gate
from rsim import Circuit

BASE = "minecraft:smooth_stone"
WIRE = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"

CELL_DZ = 24          # z between tape cells
BOOST_EVERY = 12


def _rep(facing: str) -> str:
    return f"minecraft:repeater[facing={facing},delay=1]"


def _boost_at(i: int) -> bool:
    """Booster positions within a run.

    The first goes at the SECOND cell, not the twelfth. A run does not
    necessarily start at full strength -- it continues from an earlier
    segment and may arrive with almost nothing left -- so counting twelve
    from this run's own start lets the signal die before the first booster.
    Index 1 is the earliest position where a repeater still has the run's
    own first cell behind it to read from.
    """
    return i >= 1 and (i - 1) % BOOST_EVERY == 0


def _run_x(s: Structure, y: int, z: int, x0: int, x1: int, facing: str = "west"):
    """Dust along x, with boosters so the run survives its length."""
    step = 1 if x1 >= x0 else -1
    for i, x in enumerate(range(x0, x1 + step, step)):
        s.set(x, y - 1, z, BASE)
        s.set(x, y, z, _rep(facing) if _boost_at(i) else WIRE)


def _run_z(s: Structure, y: int, x: int, z0: int, z1: int, facing: str):
    """Dust along z, with the same booster rule."""
    step = 1 if z1 >= z0 else -1
    for i, z in enumerate(range(z0, z1 + step, step)):
        s.set(x, y - 1, z, BASE)
        s.set(x, y, z, _rep(facing) if _boost_at(i) else WIRE)


def emit_tape(n_cells: int, origin=(0, 64, 0)) -> tuple[Structure, dict]:
    """A tape of `n_cells` one-bit cells with an addressed read port."""
    n_bits = max(1, (n_cells - 1).bit_length())
    if (1 << n_bits) != n_cells:
        raise ValueError("cell count must be a power of two")

    ox, oy, oz = origin
    s = Structure()

    # --- decoder, west of the cells --------------------------------------
    dec_s, dec_m = dec.emit_decoder(n_bits, origin=(ox, oy, oz))
    for p, b in dec_s.blocks.items():
        s.set(*p, b)
    # Its output lamps become plain wiring; the select lines carry on east.
    for k in range(n_cells):
        s.blocks.pop(dec_m["outputs"][k], None)
    sel_x = dec_m["outputs"][0][0]
    sel_y = dec_m["outputs"][0][1]

    cell_x = sel_x + 40
    marks = {"address_levers": dec_m["levers"], "cells": {}, "read_lamp": None}

    and_outs = []
    for k in range(n_cells):
        cz = oz + k * CELL_DZ
        dz_row = dec.row_z(oz, k)
        gate_x = cell_x + 14

        # The cell itself. A latch spans cz-5 .. cz+11 in z and reaches up to
        # torch level, so nothing may be routed across that box.
        lat_s, lat_m = emit_latch(origin=(cell_x, oy, cz),
                                  with_lamp=False, with_levers=True)
        for p_, b in lat_s.blocks.items():
            s.set(*p_, b)
        marks["cells"][k] = {"set": lat_m["levers"]["set"],
                             "reset": lat_m["levers"]["reset"],
                             "torch_b": lat_m["torch_b"]}
        tb = lat_m["torch_b"]
        ty = tb[1]

        # Value tap: south of torch B, where only that torch reaches it,
        # then straight east clear of the latch.
        val_z = tb[2] + 1
        s.set(tb[0], ty - 1, val_z, BASE)
        s.set(tb[0], ty, val_z, WIRE)
        _run_x(s, ty, val_z, tb[0], gate_x - 1)

        # Select line: east out of the decoder, down the approach lane, then
        # AROUND the cell -- north of it, past it, and back south -- before
        # climbing to the value's level. Routing it straight at the value's
        # level would drive it through the latch, overwriting the cell's own
        # wiring and shorting its feedback loops.
        bypass_z = cz - 8
        turn_x = gate_x - 4
        # Each cell gets its OWN column to drop down. The decoder's rows are
        # four apart while the cells are twenty-four, so every select line
        # has to travel a different distance south -- run them all down one
        # shared column and their paths overlap and short into a single net,
        # which selects every cell at once.
        approach_x = cell_x - 12 - 3 * k
        _run_x(s, sel_y, dz_row, sel_x, approach_x)
        _run_z(s, sel_y, approach_x, dz_row, bypass_z,
               "north" if bypass_z > dz_row else "south")
        _run_x(s, sel_y, bypass_z, approach_x, turn_x)
        sel_z = cz + 10
        _run_z(s, sel_y, turn_x, bypass_z, sel_z, "north")
        # Climb three levels to meet the value line.
        y, xx = sel_y, turn_x
        while y < ty:
            y, xx = y + 1, xx + 1
            s.set(xx, y - 1, sel_z, BASE)
            s.set(xx, y, sel_z, WIRE)

        and_outs.append(and_gate(s, gate_x, ty, val_z, sel_z))

    # --- read bus: OR of every AND output --------------------------------
    bus_x = max(o[0] for o in and_outs) + 2
    bus_y = and_outs[0][1]
    z_lo = min(o[2] for o in and_outs)
    z_hi = max(o[2] for o in and_outs)
    # The bus runs north, toward the lamp at its near end. Boosters are
    # one-way, so running it the other way lets only the nearest cell reach
    # the readout -- and then by direct adjacency rather than by the bus.
    _run_z(s, bus_y, bus_x, z_hi, z_lo, "south")
    for o in and_outs:
        _run_x(s, bus_y, o[2], o[0], bus_x)

    s.set(bus_x, bus_y - 1, z_lo - 1, BASE)
    s.set(bus_x, bus_y, z_lo - 1, LAMP)
    marks["read_lamp"] = (bus_x, bus_y, z_lo - 1)
    marks["bounds"] = s.bounds()
    return s, marks


def check_tape(n_cells: int = 2, origin=(0, 64, 0)) -> list:
    """Load every pattern into the cells, read every address, report errors."""
    s, m = emit_tape(n_cells, origin=origin)
    c = Circuit(s.blocks)
    n_bits = max(1, (n_cells - 1).bit_length())
    problems = []

    # A latch cannot start with both torches lit -- that is not one of its
    # two stable states, and the solver rightly refuses to pick one. Seed
    # every cell holding 0: torch A lit, torch B out.
    cold = set(c.torches) - {m["cells"][k]["torch_b"] for k in range(n_cells)}

    for pattern in range(1 << n_cells):
        # Load the tape: pulse SET or RESET on each cell, then release.
        state = cold
        for k in range(n_cells):
            want = (pattern >> k) & 1
            lever = m["cells"][k]["set" if want else "reset"]
            state = c.solve({lever}, initial_lit=state)["lit_torches"]
            state = c.solve(set(), initial_lit=state)["lit_torches"]

        for addr in range(n_cells):
            on = {m["address_levers"][b] for b in range(n_bits)
                  if (addr >> b) & 1}
            res = c.solve(on, initial_lit=state)
            got = int(m["read_lamp"] in res["lamps"])
            want = (pattern >> addr) & 1
            if got != want:
                problems.append((f"pattern {pattern:0{n_cells}b}",
                                 f"addr {addr}", f"got {got} want {want}"))
    return problems
