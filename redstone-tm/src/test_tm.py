"""Tests for the golden model. Run: python3 src/test_tm.py

If these fail, fix them before you place a single block -- the simulator is
what tells you whether the circuit is wrong, so it has to be right first.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from tm import Machine, run  # noqa: E402

HERE = Path(__file__).parent.parent
failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<34} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


def brute_zeros_ones(w: str) -> bool:
    n = len(w) // 2
    return len(w) % 2 == 0 and w == "0" * n + "1" * n


def brute_parity(w: str) -> bool:
    return w.count("1") % 2 == 0


def words(maxlen: int):
    yield ""
    for n in range(1, maxlen + 1):
        for i in range(2**n):
            yield format(i, f"0{n}b")


print("zeros_ones: hand-picked cases")
zo = Machine.from_json(HERE / "machines" / "zeros_ones.json")
for w, want in [
    ("", True), ("01", True), ("0011", True), ("000111", True),
    ("0", False), ("1", False), ("10", False), ("001", False),
    ("011", False), ("0101", False), ("1100", False), ("00111", False),
]:
    check(f"zeros_ones({w!r})", run(zo, w, tape_length=32).accepted, want)

print("\nzeros_ones: exhaustive vs brute force, |w| <= 10")
bad = [w for w in words(10) if run(zo, w, tape_length=48, max_steps=20000).accepted != brute_zeros_ones(w)]
check("all 2047 words agree", bad[:5], [])

print("\nparity: exhaustive vs brute force, |w| <= 10")
pa = Machine.from_json(HERE / "machines" / "parity.json")
bad = [w for w in words(10) if run(pa, w, tape_length=48).accepted != brute_parity(w)]
check("all 2047 words agree", bad[:5], [])

print("\nsanity: halting and determinism")
r = run(zo, "000111", tape_length=32, trace=True)
check("halts", r.halted, True)
check("trace recorded", len(r.trace) > 0, True)
check("delta is a function", len(zo.delta), len({k for k in zo.delta}))
# 4 states -> 2 bits, 4 tape symbols -> 2 bits; address = 4 bits = 16 rows,
# output = 2 (next state) + 2 (write symbol) + 1 (direction) = 5 lines.
check("parity rom shape", pa.rom_shape(), (16, 5))
check("zeros_ones rom shape", zo.rom_shape(), (128, 8))

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all tests passed")
