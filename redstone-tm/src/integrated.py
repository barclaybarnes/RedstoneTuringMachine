"""Decoder and delta-ROM wired together into one unit.

Separately, the decoder turns 4 levers into one live row and the ROM turns
one live row into five output bits. Joined, they are the transition-lookup
unit of a Turing machine: set the current state and read symbol as a binary
address, read the next state, write symbol and head direction off the lamps.

This is also where the project's central claim stops being a sentence and
becomes a thing you can stand in front of. The ROM alone needs one lever per
address -- 16 switches for 16 rows, and 2^n in general. With the decoder in
front of it the same 16 rows are selected by 4 switches. Width still grows as
2^n, but the number of inputs, and the depth of logic between an input and a
selected row, grows as log2 of that. That is the whole argument for why a
tape of n cells costs ceil(log2 n) bits of head position rather than n wires.

Layout
------
The decoder sits west, the ROM east, rows aligned in z so that output row k
of the decoder feeds address row k of the ROM. The ROM's own levers are
dropped: its rows are driven by the decoder's output torches instead.

    [ address levers ] -> [ rails | kill lines | inverters ] -> [ ROM rows ]
             4 levers              decoder                     5 lamps per row
"""

from __future__ import annotations

import decoder as dec
import romgeom as rg
from emit import Structure
from rom import RomTable


def emit_integrated(rom: RomTable, origin=(0, 64, 0)) -> tuple[Structure, dict]:
    """Decoder + ROM as a single circuit addressed by binary levers."""
    ox, oy, oz = origin
    n_bits = rom.addr_bits
    if (1 << n_bits) != len(rom.rows):
        raise ValueError("ROM row count must be 2^addr_bits")
    if dec.ZSTEP != rg.ZSTEP:
        raise ValueError(f"row pitch mismatch: decoder {dec.ZSTEP} vs rom {rg.ZSTEP}")

    s, marks = dec.emit_decoder(n_bits, origin=origin)

    # The decoder's output torches sit one level above its kill lines. Drop
    # the lamps that terminated them -- the ROM rows take their place.
    ky = oy + dec.KILL_DY
    out_y = ky + 1
    kill_end = max(dec.rail_x(ox, b, p)
                   for b in range(n_bits) for p in (0, 1)) + 4
    torch_x = kill_end + 2
    for k in range(len(rom.rows)):
        lamp = marks["outputs"][k]
        s.blocks.pop(lamp, None)

    # The ROM starts just east of the torches, at torch level, rows aligned.
    rom_origin = (torch_x + 1, out_y - 1, oz)
    rom_s, rom_marks = rg.emit_rom(rom, origin=rom_origin, labels=True)

    # Drop the ROM's levers: each row is now driven by a decoder output.
    for lv in rom_marks["levers"]:
        s.blocks.pop(lv, None)
        rom_s.blocks.pop(lv, None)

    for p, b in rom_s.blocks.items():
        s.set(*p, b)

    # Bridge each decoder torch to its ROM row.
    for k in range(len(rom.rows)):
        z = rg.row_z(oz, k)
        s.set(torch_x + 1, out_y - 1, z, rg.BASE)
        s.set(torch_x + 1, out_y, z, rg.WIRE)

    marks["rom_lamps"] = rom_marks["lamps"]
    marks["rom_origin"] = rom_origin
    marks["connections"] = rom_marks["bridges"]
    marks["bounds"] = s.bounds()
    return s, marks
