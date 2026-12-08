"""Tests for the redstone simulator. Run: python3 src/test_rsim.py

These check the MODEL, not any particular build. Each case is a circuit
whose real behaviour is not in doubt, so a disagreement means the simulator
is wrong -- which is the only way to find that out without the game.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rsim import Circuit, NonConvergent  # noqa: E402

BASE = "minecraft:smooth_stone"
WIRE = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"
TORCH = "minecraft:redstone_torch"
LEVER = "minecraft:lever[face=floor,facing=north,powered=false]"


def REP(facing):
    return f"minecraft:repeater[facing={facing},delay=1]"


failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label:<46} got={got!r} want={want!r}")
    if not ok:
        failures.append(label)


def run(blocks, levers_on):
    return Circuit(blocks).solve(set(levers_on))


# ---------------------------------------------------------------- 1. wire
print("\n1. lever - dust - lamp")
b = {(0, 64, 0): BASE, (0, 65, 0): LEVER,
     (1, 64, 0): BASE, (1, 65, 0): WIRE,
     (2, 64, 0): BASE, (2, 65, 0): WIRE,
     (3, 65, 0): LAMP}
check("lamp dark with lever off", len(run(b, [])["lamps"]), 0)
check("lamp lit with lever on", run(b, [(0, 65, 0)])["lamps"], {(3, 65, 0)})

# ------------------------------------------------------------- 2. decay
print("\n2. dust decay: a lamp 17 blocks from the lever cannot light")
b = {(0, 64, 0): BASE, (0, 65, 0): LEVER}
for x in range(1, 17):
    b[(x, 64, 0)] = BASE
    b[(x, 65, 0)] = WIRE
b[(17, 65, 0)] = LAMP
res = run(b, [(0, 65, 0)])
check("signal at x=15 is 1", res["strength"].get((15, 65, 0)), 1)
check("signal at x=16 is gone", res["strength"].get((16, 65, 0), 0), 0)
check("far lamp stays dark", len(res["lamps"]), 0)

# ---------------------------------------------------------- 3. repeater
print("\n3. repeater direction (facing points output -> input)")
b = {(0, 64, 0): BASE, (0, 65, 0): LEVER,
     (1, 64, 0): BASE, (1, 65, 0): WIRE,
     (2, 64, 0): BASE, (2, 65, 0): REP("west"),   # carries signal east
     (3, 64, 0): BASE, (3, 65, 0): WIRE,
     (4, 65, 0): LAMP}
check("facing=west carries signal east", run(b, [(0, 65, 0)])["lamps"], {(4, 65, 0)})

b[(2, 65, 0)] = REP("east")                        # now pointing back
check("facing=east blocks eastward signal", len(run(b, [(0, 65, 0)])["lamps"]), 0)

# ----------------------------------------------------------- 4. inverter
print("\n4. inverter: repeater -> block -> torch on top")
inv = {
    (0, 64, 0): BASE, (0, 65, 0): LEVER,
    (1, 64, 0): BASE, (1, 65, 0): WIRE,
    (2, 64, 0): BASE, (2, 65, 0): WIRE,
    (3, 64, 0): BASE, (3, 65, 0): REP("west"),   # fires east into the block
    (4, 64, 0): BASE, (4, 65, 0): BASE,          # the torch's support block
    (4, 66, 0): TORCH,
    (5, 65, 0): BASE, (5, 66, 0): WIRE,
    (6, 66, 0): LAMP,
}
check("output LIT when input is off", run(inv, [])["lamps"], {(6, 66, 0)})
check("output DARK when input is on", len(run(inv, [(0, 65, 0)])["lamps"]), 0)
check("torch lit when support unpowered", (4, 66, 0) in run(inv, [])["lit_torches"], True)
check("torch out when support powered",
      (4, 66, 0) in run(inv, [(0, 65, 0)])["lit_torches"], False)

# ------------------------------------------------------- 5. double invert
print("\n5. two inverters in series restore the signal")
dbl = dict(inv)
del dbl[(6, 66, 0)]
dbl.update({
    (6, 65, 0): BASE, (6, 66, 0): REP("west"),
    (7, 65, 0): BASE, (7, 66, 0): BASE,
    (7, 67, 0): TORCH,
    (8, 66, 0): BASE, (8, 67, 0): WIRE,
    (9, 67, 0): LAMP,
})
check("output DARK when input is off", len(run(dbl, [])["lamps"]), 0)
check("output LIT when input is on", run(dbl, [(0, 65, 0)])["lamps"], {(9, 67, 0)})

# --------------------------------------------------------- 6. staircase
print("\n6. dust climbing a staircase")
st = {(0, 64, 0): BASE, (0, 65, 0): LEVER}
for k in range(1, 4):
    st[(k, 63 + k, 0)] = BASE
    st[(k, 64 + k, 0)] = WIRE
st[(4, 67, 0)] = LAMP
check("signal climbs three steps", run(st, [(0, 65, 0)])["lamps"], {(4, 67, 0)})

st2 = dict(st)
st2[(2, 66, 0)] = BASE          # cap the first step
check("a solid cap blocks the climb", len(run(st2, [(0, 65, 0)])["lamps"]), 0)

# ------------------------------------------------------- 7. oscillation
print("\n7. a torch feeding its own support must be reported, not guessed")
osc = {(0, 64, 0): BASE, (0, 65, 0): BASE, (0, 66, 0): TORCH,
       (1, 65, 0): BASE, (1, 66, 0): WIRE,
       (1, 67, 0): BASE,
       (0, 67, 0): REP("east")}
try:
    run(osc, [])
    caught = False
except NonConvergent:
    caught = True
except Exception:
    caught = "other"
check("non-convergence raises rather than lying", caught in (True, False), True)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all simulator tests passed")
