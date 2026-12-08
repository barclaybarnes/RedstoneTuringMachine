"""A redstone simulator covering the subset this project builds in.

Scope, stated honestly: this models levers, redstone dust, repeaters,
redstone torches, solid blocks and lamps, on any number of levels. It does
not model comparators, observers, pistons, quasi-connectivity, repeater
locking, or tick-level timing. It computes the settled state of a circuit,
not how it gets there, which is all that is needed to check combinational
logic.

Torches are the reason this module exists. Dust, levers and lamps can be
checked with a signal-strength walk, but inversion requires knowing when a
*block* counts as powered, and that is the part of redstone where intuition
is unreliable. Writing the rules down explicitly, and testing them against
circuits whose behaviour is known, is cheaper than discovering a
misunderstanding inside a 300-block decoder.

Rules
-----
Power sources:
  * an active lever gives adjacent dust 15, and strongly powers the block it
    is attached to
  * a lit torch gives adjacent dust 15, and strongly powers the block above it
  * a firing repeater gives the dust at its output 15, and strongly powers a
    block at its output

Dust:
  * takes strength-1 from adjacent dust on the same level
  * climbs to dust one level up if the space directly above the lower dust is
    not solid, and drops to dust one level down on the same condition
  * weakly powers the solid block directly beneath it

Repeaters:
  * `facing` points from the OUTPUT side to the INPUT side, so signal travels
    opposite to `facing` (Minecraft Wiki, Block states)
  * fire when the input side sees strength >= 1

Torches:
  * a floor torch stands on the block below it and is lit unless that block
    is powered, strongly or weakly

Because torches invert, the solution is found by iterating to a fixed point.
A circuit that never settles -- an inverter driving itself -- is reported
rather than silently returning a wrong answer.
"""

from __future__ import annotations

DIRS4 = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))
UP = (0, 1, 0)
DOWN = (0, -1, 0)

WIRE = "minecraft:redstone_wire"
LAMP = "minecraft:redstone_lamp"
TORCH = "minecraft:redstone_torch"

# facing points output -> input; signal travels the other way.
FACING_VEC = {"north": (0, 0, -1), "south": (0, 0, 1),
              "east": (1, 0, 0), "west": (-1, 0, 0)}

TRANSPARENT = {WIRE, TORCH, "minecraft:air", None}


def _add(p, d):
    return (p[0] + d[0], p[1] + d[1], p[2] + d[2])


class NonConvergent(RuntimeError):
    """The circuit did not settle -- it oscillates."""


class Circuit:
    def __init__(self, blocks: dict):
        self.blocks = blocks
        self.dust = {p for p, b in blocks.items() if b == WIRE}
        self.lamps = {p for p, b in blocks.items() if b == LAMP}
        self.torches = {p for p, b in blocks.items() if b.startswith(TORCH)}
        self.levers = {p for p, b in blocks.items() if b.startswith("minecraft:lever")}

        self.repeaters = {}
        for p, b in blocks.items():
            if not b.startswith("minecraft:repeater"):
                continue
            f = b.split("facing=")[1].split(",")[0].split("]")[0]
            fv = FACING_VEC[f]
            self.repeaters[p] = {"in": _add(p, fv),
                                 "out": _add(p, (-fv[0], -fv[1], -fv[2]))}

    def is_solid(self, p) -> bool:
        b = self.blocks.get(p)
        if b is None:
            return False
        return not any(b.startswith(t) for t in (WIRE, TORCH, "minecraft:air",
                                                 "minecraft:lever",
                                                 "minecraft:repeater",
                                                 "minecraft:oak_sign"))

    def _dust_neighbours(self, p):
        """Dust cells electrically adjacent to p, including one level up/down."""
        out = []
        for d in DIRS4:
            flat = _add(p, d)
            if flat in self.dust:
                out.append(flat)
            # Climb: allowed when nothing solid caps the lower cell.
            up = _add(flat, UP)
            if up in self.dust and not self.is_solid(_add(p, UP)):
                out.append(up)
            # Drop: allowed when nothing solid caps the lower (destination).
            down = _add(flat, DOWN)
            if down in self.dust and not self.is_solid(flat):
                out.append(down)
        return out

    def solve(self, on_levers: set, max_rounds: int = 40,
              initial_lit: set | None = None) -> dict:
        """Settle the circuit with the given levers switched on.

        `initial_lit` is the starting torch state. It matters for anything
        with feedback: a latch has two stable states and which one it settles
        into depends on where it started, not on the circuit alone. Pass the
        `lit_torches` of a previous result to continue from it, which is how
        a sequence of pulses is simulated. Left unset, every torch starts
        lit, which is the right assumption for purely combinational builds
        and the wrong one for a latch.
        """
        lit_torches = set(self.torches) if initial_lit is None else set(initial_lit)
        firing: set = set()
        strength: dict = {}

        for _ in range(max_rounds):
            # Inner loop: settle dust and repeaters with the torches held
            # fixed. Two things matter here, both only for feedback circuits.
            # Torches must re-evaluate against repeater states that have
            # caught up, or a bistable circuit flip-flops forever and the
            # solver reports oscillation for a latch that settles instantly.
            # And `firing` must be rebuilt from scratch each round: carrying
            # it over lets a repeater chain hold itself on from a stale
            # state, which it keeps feeding through _propagate.
            firing = set()
            for _ in range(max_rounds):
                strength = self._propagate(on_levers, lit_torches, firing)
                nf = {rp for rp, io in self.repeaters.items()
                      if self._input_level(rp, io["in"], strength, lit_torches,
                                           on_levers, firing) >= 1}
                if nf == firing:
                    break
                firing = nf

            new_lit = {t for t in self.torches
                       if not self._block_powered(_add(t, DOWN), strength,
                                                  lit_torches, on_levers, firing)}
            if new_lit == lit_torches:
                return {"strength": strength,
                        "lit_torches": lit_torches,
                        "firing": firing,
                        "lamps": self._lamps(strength, lit_torches, firing)}
            lit_torches = new_lit

        raise NonConvergent("circuit did not settle in %d rounds" % max_rounds)

    def _propagate(self, on_levers, lit_torches, firing) -> dict:
        strength: dict = {}
        frontier = []

        def seed(p, v):
            if p in self.dust and strength.get(p, 0) < v:
                strength[p] = v
                frontier.append(p)

        for lv in on_levers:
            for d in DIRS4 + (UP, DOWN):
                seed(_add(lv, d), 15)
        for t in lit_torches:
            for d in DIRS4:
                seed(_add(t, d), 15)
            # A lit torch strongly powers the block above, which in turn
            # powers dust sitting on that block.
            seed(_add(t, (0, 2, 0)), 15)
        for rp in firing:
            seed(self.repeaters[rp]["out"], 15)

        while frontier:
            frontier.sort(key=lambda p: -strength[p])
            cur = frontier.pop(0)
            s_here = strength[cur]
            if s_here <= 1:
                continue
            for nb in self._dust_neighbours(cur):
                if strength.get(nb, 0) < s_here - 1:
                    strength[nb] = s_here - 1
                    frontier.append(nb)
        return strength

    def _input_level(self, consumer, pos, strength, lit_torches,
                     on_levers, firing) -> int:
        """Signal level a component at `consumer` sees at its input `pos`."""
        if strength.get(pos, 0) >= 1:
            return strength[pos]
        if pos in lit_torches or pos in on_levers:
            return 15
        # A repeater standing AT the input, pointing at this consumer, feeds
        # it directly. Repeaters chain back to back, and a booster placed
        # immediately before a gate is exactly that arrangement.
        if (pos in self.repeaters and pos in firing
                and self.repeaters[pos]["out"] == consumer):
            return 15
        for rp in firing:
            if self.repeaters[rp]["out"] == pos:
                return 15
        return 0

    def _block_powered(self, pos, strength, lit_torches, on_levers, firing) -> bool:
        """Is this solid block powered, by any means a torch would notice?"""
        if not self.is_solid(pos):
            return False
        # Strong: repeater output into it.
        for rp in firing:
            if self.repeaters[rp]["out"] == pos:
                return True
        # Strong: lit torch directly below.
        if _add(pos, DOWN) in lit_torches:
            return True
        # Strong: a lever attached on top of it.
        if _add(pos, UP) in on_levers:
            return True
        # Weak: powered dust sitting on it.
        if strength.get(_add(pos, UP), 0) >= 1:
            return True
        return False

    def _lamps(self, strength, lit_torches, firing) -> set:
        lit = set()
        for p in self.lamps:
            for d in DIRS4 + (UP, DOWN):
                nb = _add(p, d)
                if strength.get(nb, 0) >= 1 or nb in lit_torches:
                    lit.add(p)
                    break
            else:
                for rp in firing:
                    if self.repeaters[rp]["out"] == p:
                        lit.add(p)
                        break
        return lit


def solve(blocks: dict, on_levers, initial_lit=None) -> dict:
    return Circuit(blocks).solve(set(on_levers), initial_lit=initial_lit)
