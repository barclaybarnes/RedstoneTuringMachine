#!/usr/bin/env python3
"""CLI: emit datapacks and size up machines before you commit to building one.

    python3 src/build.py smoketest --pack-format 48
    python3 src/build.py plan machines/parity.json --tape 16

`smoketest` is step 1 of the build order: a circuit small enough to verify by
eye, whose only job is to prove that generate -> load -> /function -> blocks
in the world actually works end to end on your setup.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from emit import Structure, chunk_build, write_datapack
from tm import Machine

# Repository root, derived from this file rather than from the working
# directory, so the CLI behaves the same whether it is run from the repo root
# or from inside src/.
REPO_ROOT = Path(__file__).resolve().parent.parent


def resolve_machine(arg: str) -> Path:
    """Find a machine spec whether the path is given relative to the repo
    root, the current directory, or just as a bare name.

    Running `python3 build.py rom machines/parity.json` from inside src/ is a
    natural thing to do and used to fail with a bare FileNotFoundError. All of
    these now work, from anywhere:

        machines/parity.json
        parity.json
        parity
        ../machines/parity.json
    """
    given = Path(arg)
    candidates = [
        given,
        REPO_ROOT / given,
        REPO_ROOT / "machines" / given.name,
        REPO_ROOT / "machines" / f"{given.name}.json",
    ]
    for c in candidates:
        if c.is_file():
            return c

    available = sorted(p.name for p in (REPO_ROOT / "machines").glob("*.json"))
    raise SystemExit(
        f"error: could not find machine spec {arg!r}\n"
        f"  looked in: {', '.join(str(c) for c in candidates[:3])}\n"
        f"  available in {REPO_ROOT / 'machines'}: {', '.join(available) or '(none)'}\n"
        f"  tip: a bare name works too, e.g. 'parity'"
    )


def resolve_out(arg: str) -> Path:
    """Datapack output goes under the repo root unless an absolute path is
    given, so `--out out/rom` lands in the same place from either directory."""
    p = Path(arg)
    return p if p.is_absolute() else REPO_ROOT / p

# --------------------------------------------------------------------------
# Block palette.
#
# CAUTION: orientation properties are the easiest thing to get wrong from
# memory, and a repeater facing the wrong way looks fine and does nothing. Do
# not trust these strings. Place one of each by hand in-game, point at it, and
# read the properties off the F3 debug screen ("Targeted Block" panel), then
# correct this table. That five-minute check will save you an evening.
# --------------------------------------------------------------------------
BASE = "minecraft:smooth_stone"
WIRE = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"
BLOCK_OF_REDSTONE = "minecraft:redstone_block"
AIR = "minecraft:air"


def repeater(facing: str = "east", delay: int = 1) -> str:
    """delay is 1-4 redstone ticks (each redstone tick = 2 game ticks = 0.1s)."""
    assert 1 <= delay <= 4, "repeater delay must be 1-4"
    return f"minecraft:repeater[facing={facing},delay={delay}]"


def lever(face: str = "floor", facing: str = "north", powered: bool = False) -> str:
    return f"minecraft:lever[face={face},facing={facing},powered={str(powered).lower()}]"


def smoketest(origin: tuple[int, int, int] = (0, 64, 0)) -> Structure:
    """Lever -> dust -> repeater -> dust -> lamp, on a stone strip.

    Everything you need step 2 to work is here in miniature: a power source, a
    wire run long enough to need a repeater, and a visible output.
    """
    ox, oy, oz = origin
    s = Structure()

    # Support layer first -- to_commands() sorts bottom-up so this lands before
    # anything that needs to rest on it.
    s.fill(ox, oy, oz, ox + 20, oy, oz, BASE)

    s.set(ox, oy + 1, oz, lever())
    # Dust decays after 15 blocks, so a repeater has to break the run.
    for x in range(ox + 1, ox + 15):
        s.set(x, oy + 1, oz, WIRE)
    s.set(ox + 15, oy + 1, oz, repeater("east", 1))
    for x in range(ox + 16, ox + 20):
        s.set(x, oy + 1, oz, WIRE)
    s.set(ox + 20, oy + 1, oz, LAMP)
    return s


def clear_region(origin: tuple[int, int, int], size: tuple[int, int, int]) -> str:
    ox, oy, oz = origin
    dx, dy, dz = size
    return f"fill {ox} {oy} {oz} {ox + dx} {oy + dy} {oz + dz} minecraft:air"


def cmd_smoketest(args: argparse.Namespace) -> None:
    origin = tuple(args.origin)
    s = smoketest(origin)
    # Clear before placing, not after: to_commands() is sorted bottom-up, so an
    # air fill folded into the Structure would land above the circuit in y order
    # and therefore later in the command stream.
    cmds = [clear_region(origin, (20, 4, 0))] + s.to_commands()
    fns = chunk_build(cmds, args.namespace, per_file=args.per_file, stagger=args.stagger)
    fns["clear"] = [clear_region(origin, (20, 4, 0))]
    root = write_datapack(
        resolve_out(args.out),
        args.namespace,
        fns,
        pack_format=args.pack_format,
        description="Redstone TM -- smoke test",
        function_dir=args.function_dir,
    )
    print(f"wrote {root}")
    print(f"  {len(s.blocks)} blocks -> {len(cmds)} commands "
          f"({100 * (1 - len(cmds) / max(1, len(s.blocks))):.0f}% saved by fill-compression)")
    print()
    print("In game:")
    print(f"  1. copy the folder into <world>/datapacks/")
    print(f"  2. /reload          (then /datapack list to confirm it loaded)")
    print(f"  3. /function {args.namespace}:build")
    print(f"  4. flip the lever; the lamp at the far end should light")
    print(f"  /function {args.namespace}:clear removes it again")


def _clear_bounds(s, pad_up: int = 4, pad_side: int = 2) -> str:
    """Air-fill the structure's bounding box, with headroom.

    This is not tidiness. Dust only climbs a step if the space directly above
    the lower dust is clear, so a stray terrain block sitting over a riser
    breaks the circuit in a way that is almost impossible to spot by eye.
    """
    (x1, y1, z1), (x2, y2, z2) = s.bounds()
    return (f"fill {x1 - pad_side} {y1} {z1 - pad_side} "
            f"{x2 + pad_side} {y2 + pad_up} {z2 + pad_side} minecraft:air")


def cmd_rom(args: argparse.Namespace) -> None:
    """Emit the delta-ROM for a machine as a datapack."""
    from rom import build_rom
    from romgeom import emit_rom
    from tm import Machine

    m = Machine.from_json(resolve_machine(args.machine))
    rom = build_rom(m)
    origin = tuple(args.origin)
    s, marks = emit_rom(rom, origin=origin)

    cmds = [_clear_bounds(s)] + s.to_commands()
    fns = chunk_build(cmds, args.namespace, per_file=args.per_file, stagger=args.stagger)
    fns["clear"] = [_clear_bounds(s)]

    root = write_datapack(
        resolve_out(args.out), args.namespace, fns,
        pack_format=args.pack_format,
        description=f"delta-ROM for {m.name}",
        function_dir=args.function_dir,
    )

    (x1, y1, z1), (x2, y2, z2) = marks["bounds"]
    print(f"wrote {root}")
    print(f"  machine     {m.name}: {len(rom.rows)} rows x {rom.out_bits} bits")
    print(f"  connections {marks['bridges']} (one per set bit)")
    print(f"  boosters    {marks['boosters']} row repeaters"
          f"{' (none needed at this width)' if not marks['boosters'] else ''}")
    print(f"  blocks      {len(s.blocks)} -> {len(cmds)} commands")
    print(f"  bounds      ({x1},{y1},{z1}) to ({x2},{y2},{z2})")
    print()
    print(f"  levers  x={origin[0]}, one per row, every {_zstep()} blocks south")
    print(f"  lamps   2 blocks south of each row: {' '.join(_bit_labels(rom))}")
    print()
    print("In game:")
    print(f"  1. copy the folder into <world>/datapacks/ and /reload")
    print(f"  2. /function {args.namespace}:build")
    print(f"  3. stand at {origin[0]} {origin[1] + 1} {origin[2]} and look south")
    print(f"  4. flip ONE lever; read the lamps against the table in the README")


def _zstep() -> int:
    from romgeom import ZSTEP
    return ZSTEP


def _bit_labels(rom) -> list[str]:
    sb, yb = rom.state_bits, rom.symbol_bits
    return ([f"S{i}" for i in range(sb)]
            + [f"W{i}" for i in range(yb)]
            + ["DIR"])


def cmd_orient(args: argparse.Namespace) -> None:
    """Emit the repeater-orientation test rig."""
    from romgeom import orient_test

    origin = tuple(args.origin)
    s, marks = orient_test(origin)
    cmds = [_clear_bounds(s)] + s.to_commands()
    fns = chunk_build(cmds, args.namespace, per_file=args.per_file, stagger=args.stagger)
    fns["clear"] = [_clear_bounds(s)]

    root = write_datapack(
        resolve_out(args.out), args.namespace, fns,
        pack_format=args.pack_format,
        description="Repeater orientation test",
        function_dir=args.function_dir,
    )
    print(f"wrote {root}  ({len(s.blocks)} blocks)")
    print()
    print("Four arms, each lever - dust - repeater - dust - lamp, labelled")
    print("by sign. Two run south, two run east; in each pair the repeaters")
    print("face opposite ways.")
    print()
    print("A repeater's `facing` is the direction from its OUTPUT side to")
    print("its INPUT side, so signal travels the OPPOSITE way to `facing`.")
    print("Flip all four levers; exactly these two should light:")
    for label, pos in marks["expected_lit"].items():
        print(f"    {label:<22} lamp at {pos[0]} {pos[1]} {pos[2]}")
    print("The other two stay dark. This rig confirms the rule rather than")
    print("discovering it, and the test suite checks the same prediction.")


def cmd_tape(args: argparse.Namespace) -> None:
    """Emit the addressed tape array."""
    from tape import emit_tape

    st, marks = emit_tape(args.cells, origin=tuple(args.origin))
    cmds = [_clear_bounds(st)] + st.to_commands()
    fns = chunk_build(cmds, args.namespace, per_file=args.per_file, stagger=args.stagger)
    fns["clear"] = [_clear_bounds(st)]
    root = write_datapack(
        resolve_out(args.out), args.namespace, fns,
        pack_format=args.pack_format,
        description=f"{args.cells}-cell addressed tape",
        function_dir=args.function_dir,
    )
    (x1, y1, z1), (x2, y2, z2) = marks["bounds"]
    print(f"wrote {root}")
    print(f"  cells       {args.cells}, one bit each")
    print(f"  address     {len(marks['address_levers'])} bits")
    print(f"  blocks      {len(st.blocks)} -> {len(cmds)} commands")
    print(f"  bounds      ({x1},{y1},{z1}) to ({x2},{y2},{z2})")
    print()
    print("  address levers:")
    for b, lv in enumerate(marks["address_levers"]):
        print(f"      bit {b}  at {lv[0]} {lv[1]} {lv[2]}   (value {1 << b})")
    print()
    print("  per-cell SET / RESET levers:")
    for k in sorted(marks["cells"]):
        c = marks["cells"][k]
        print(f"      cell {k}: SET {c['set'][0]} {c['set'][1]} {c['set'][2]}"
              f"   RESET {c['reset'][0]} {c['reset'][1]} {c['reset'][2]}")
    rl = marks["read_lamp"]
    print()
    print(f"  read lamp at {rl[0]} {rl[1]} {rl[2]}")
    print()
    print("  Load the tape with the SET/RESET levers (flip on, then OFF --")
    print("  the cell keeps its value). Then set an address: the read lamp")
    print("  shows the contents of whichever cell the address names.")


def cmd_latch(args: argparse.Namespace) -> None:
    """Emit a single RS latch -- one bit of memory."""
    from latch import emit_latch

    st, marks = emit_latch(origin=tuple(args.origin))
    cmds = [_clear_bounds(st)] + st.to_commands()
    fns = chunk_build(cmds, args.namespace, per_file=args.per_file, stagger=args.stagger)
    fns["clear"] = [_clear_bounds(st)]
    root = write_datapack(
        resolve_out(args.out), args.namespace, fns,
        pack_format=args.pack_format, description="RS latch: one bit of memory",
        function_dir=args.function_dir,
    )
    (x1, y1, z1), (x2, y2, z2) = marks["bounds"]
    print(f"wrote {root}  ({len(st.blocks)} blocks)")
    print(f"  bounds   ({x1},{y1},{z1}) to ({x2},{y2},{z2})")
    sx, sy, sz = marks["levers"]["set"]
    rx, ry, rz = marks["levers"]["reset"]
    lx, ly, lz = marks["lamp"]
    print(f"  SET      lever at {sx} {sy} {sz}")
    print(f"  RESET    lever at {rx} {ry} {rz}")
    print(f"  bit lamp at {lx} {ly} {lz}")
    print()
    print("  Flip SET on then off: the lamp lights and STAYS lit.")
    print("  Flip RESET on then off: it goes dark and stays dark.")
    print("  Holding the value with no input is what makes it memory.")


def cmd_machine(args: argparse.Namespace) -> None:
    """Emit the decoder and delta-ROM wired together."""
    from integrated import emit_integrated
    from rom import build_rom
    from tm import Machine

    m = Machine.from_json(resolve_machine(args.machine))
    rom = build_rom(m)
    st, marks = emit_integrated(rom, origin=tuple(args.origin))
    cmds = [_clear_bounds(st)] + st.to_commands()
    fns = chunk_build(cmds, args.namespace, per_file=args.per_file, stagger=args.stagger)
    fns["clear"] = [_clear_bounds(st)]

    root = write_datapack(
        resolve_out(args.out), args.namespace, fns,
        pack_format=args.pack_format,
        description=f"{m.name}: decoder + delta-ROM",
        function_dir=args.function_dir,
    )
    (x1, y1, z1), (x2, y2, z2) = marks["bounds"]
    print(f"wrote {root}")
    print(f"  machine     {m.name}")
    print(f"  address     {rom.addr_bits} bits -> {len(rom.rows)} rows")
    print(f"  connections {marks['connections']}")
    print(f"  blocks      {len(st.blocks)} -> {len(cmds)} commands")
    print(f"  bounds      ({x1},{y1},{z1}) to ({x2},{y2},{z2})")
    print()
    print("  address levers (bit 0 westmost):")
    for b, lv in enumerate(marks["levers"]):
        print(f"      bit {b}  at {lv[0]} {lv[1]} {lv[2]}   (value {1 << b})")
    print()
    print(f"  ROM lamps start at x={marks['rom_origin'][0] + 3}, "
          f"5 per row, every {_zstep()} blocks south")
    print()
    print(f"  Set an address on the levers; its transition appears on the lamps.")


def cmd_decoder(args: argparse.Namespace) -> None:
    """Emit the binary address decoder as a datapack."""
    from decoder import emit_decoder

    n = args.bits
    st, marks = emit_decoder(n, origin=tuple(args.origin))
    cmds = [_clear_bounds(st)] + st.to_commands()
    fns = chunk_build(cmds, args.namespace, per_file=args.per_file, stagger=args.stagger)
    fns["clear"] = [_clear_bounds(st)]

    root = write_datapack(
        resolve_out(args.out), args.namespace, fns,
        pack_format=args.pack_format,
        description=f"{n}-to-{1 << n} address decoder",
        function_dir=args.function_dir,
    )
    (x1, y1, z1), (x2, y2, z2) = marks["bounds"]
    print(f"wrote {root}")
    print(f"  decoder     {n} bits -> {1 << n} outputs")
    print(f"  taps        {marks['taps']}  ({n} per output row)")
    print(f"  blocks      {len(st.blocks)} -> {len(cmds)} commands")
    print(f"  bounds      ({x1},{y1},{z1}) to ({x2},{y2},{z2})")
    print()
    print("  address levers (bit 0 first, westmost):")
    for b, lv in enumerate(marks["levers"]):
        print(f"      bit {b}  at {lv[0]} {lv[1]} {lv[2]}   (value {1 << b})")
    print()
    print("  output lamps, north to south:")
    for k in sorted(marks["outputs"])[:4]:
        px, py, pz = marks["outputs"][k]
        print(f"      row {k:<3} at {px} {py} {pz}")
    if len(marks["outputs"]) > 4:
        print(f"      ... {len(marks['outputs']) - 4} more, every 5 blocks south")
    print()
    print(f"  Set the levers to a binary address; exactly one lamp lights.")


def cmd_plan(args: argparse.Namespace) -> None:
    m = Machine.from_json(resolve_machine(args.machine))
    sb, yb = m.bits_per_state(), m.bits_per_symbol()
    rows, width = m.rom_shape()
    tape_bits = args.tape * yb
    addr_bits = max(1, (args.tape - 1).bit_length())

    print(f"machine: {m.name}")
    print(f"  states        {len(m.states):>4}  -> {sb} bits")
    print(f"  tape symbols  {len(m.tape_alphabet):>4}  -> {yb} bits")
    print(f"  transitions   {len(m.delta):>4}  of {len(m.states) * len(m.tape_alphabet)} possible")
    print()
    print(f"circuit, at tape length n = {args.tape}:")
    print(f"  ROM              {rows} rows x {width} output lines")
    print(f"  tape memory      {tape_bits} latches ({args.tape} cells x {yb} bits)")
    print(f"  head counter     {addr_bits} bits")
    print(f"  decoder depth    ~{addr_bits} stages  <- grows as log2(n), which is the")
    print(f"                                          uniformity claim in one number")
    if rows > 128:
        print()
        print(f"  NOTE: {rows} ROM rows is a lot of blocks to place and debug.")
        print(f"        Build machines/parity.json first and integrate against that.")


def main() -> None:
    # Shared flags live on a parent parser so they work either before or after
    # the subcommand name.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pack-format", type=int, default=48,
                        help="must match your game version; if the pack will not load, this is why")
    common.add_argument("--function-dir", default="function",
                        help="'function' on 1.21+, 'functions' on 1.20.6 and earlier")
    common.add_argument("--namespace", default="tm")
    common.add_argument("--out", default="out/tm_pack")
    common.add_argument("--per-file", type=int, default=8000)
    common.add_argument("--stagger", action="store_true",
                        help="spread placement over ticks instead of one big chain")

    p = argparse.ArgumentParser(
        description=__doc__, parents=[common],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("smoketest", parents=[common], help="emit a tiny verifiable circuit")
    sp.add_argument("--origin", type=int, nargs=3, default=[0, 64, 0], metavar=("X", "Y", "Z"))
    sp.set_defaults(func=cmd_smoketest)

    pp = sub.add_parser("plan", parents=[common], help="report the circuit size a machine needs")
    pp.add_argument("machine")
    pp.add_argument("--tape", type=int, default=16)
    pp.set_defaults(func=cmd_plan)

    rp = sub.add_parser("rom", parents=[common], help="emit the delta-ROM as a datapack")
    rp.add_argument("machine")
    rp.add_argument("--origin", type=int, nargs=3, default=[0, 64, 0], metavar=("X", "Y", "Z"))
    rp.set_defaults(func=cmd_rom)

    tp = sub.add_parser("tape", parents=[common], help="emit the addressed tape array")
    tp.add_argument("--cells", type=int, default=4)
    tp.add_argument("--origin", type=int, nargs=3, default=[0, 64, 0], metavar=("X", "Y", "Z"))
    tp.set_defaults(func=cmd_tape)

    lp = sub.add_parser("latch", parents=[common], help="emit one RS latch")
    lp.add_argument("--origin", type=int, nargs=3, default=[0, 64, 0], metavar=("X", "Y", "Z"))
    lp.set_defaults(func=cmd_latch)

    mp = sub.add_parser("machine", parents=[common],
                        help="emit the decoder and ROM wired together")
    mp.add_argument("machine")
    mp.add_argument("--origin", type=int, nargs=3, default=[0, 64, 0], metavar=("X", "Y", "Z"))
    mp.set_defaults(func=cmd_machine)

    dp = sub.add_parser("decoder", parents=[common], help="emit the binary address decoder")
    dp.add_argument("--bits", type=int, default=4)
    dp.add_argument("--origin", type=int, nargs=3, default=[0, 64, 0], metavar=("X", "Y", "Z"))
    dp.set_defaults(func=cmd_decoder)

    op = sub.add_parser("orient", parents=[common], help="emit the repeater-orientation test rig")
    op.add_argument("--origin", type=int, nargs=3, default=[0, 64, 0], metavar=("X", "Y", "Z"))
    op.set_defaults(func=cmd_orient)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
