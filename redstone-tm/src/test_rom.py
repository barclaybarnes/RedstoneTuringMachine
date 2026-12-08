"""Tests for the delta-ROM encoding. Run: python3 src/test_rom.py

The point of these: prove the ROM table is a faithful encoding of delta
BEFORE any of it becomes blocks. A bug caught here costs a minute; the same
bug caught in game costs an evening.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rom import build_rom, simulate_from_rom  # noqa: E402
from tm import Machine, run  # noqa: E402

HERE = Path(__file__).parent.parent
failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<44} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


def words(maxlen):
    yield ""
    for n in range(1, maxlen + 1):
        for i in range(2**n):
            yield format(i, f"0{n}b")


for name in ("parity", "zeros_ones"):
    m = Machine.from_json(HERE / "machines" / f"{name}.json")
    rom = build_rom(m)
    print(f"\n{name}: {len(rom.rows)} rows x {rom.out_bits} bits, "
          f"{rom.set_bits()} diodes")

    # 1. Shape matches what plan/ reports.
    check(f"{name}: row count = 2^addr_bits", len(rom.rows), 2**rom.addr_bits)
    check(f"{name}: shape matches Machine.rom_shape", (len(rom.rows), rom.out_bits), m.rom_shape())

    # 2. Reject is index 0, so an all-zero row means reject.
    check(f"{name}: reject state is index 0", rom.state_index[m.reject], 0)

    # 3. Every transition in delta round-trips through the encoding.
    bad = []
    for (st, sym), (nxt, wr, mv) in m.delta.items():
        ns, ws, d = rom.decode(rom.address_of(st, sym))
        if (ns, ws, d) != (rom.state_index[nxt], rom.symbol_index[wr], 1 if mv == "R" else 0):
            bad.append((st, sym))
    check(f"{name}: all {len(m.delta)} transitions round-trip", bad, [])

    # 4. Addresses with no transition are all-zero rows.
    specified = {rom.address_of(st, sy) for (st, sy) in m.delta}
    nonzero_unspecified = [a for a in range(len(rom.rows))
                           if a not in specified and any(rom.rows[a])]
    check(f"{name}: unspecified addresses are zero rows", nonzero_unspecified, [])

    # 5. THE IMPORTANT ONE. Running purely off the ROM bits -- integers only,
    #    no symbol names, no delta dict -- must agree with the reference
    #    simulator on every word. This is the circuit's view of the machine.
    disagree = []
    for w in words(10):
        want = run(m, w, tape_length=48, max_steps=20000).accepted
        got = simulate_from_rom(rom, m, w, tape_length=48, max_steps=20000)
        if got != want:
            disagree.append(w)
            if len(disagree) >= 5:
                break
    check(f"{name}: ROM-only run agrees on 2047 words", disagree, [])

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all ROM tests passed")
