"""delta-ROM encoding: the logical layer.

This module turns a transition function into the bit table a diode matrix has
to store. It is deliberately free of geometry -- no coordinates, no blocks --
so it can be tested exhaustively in Python and then driven into whatever
physical layout the build actually uses.

Address and output encoding
---------------------------
    address = state_index ++ symbol_index        (big-endian, state high)
    output  = next_state ++ write_symbol ++ direction_bit
    direction_bit: 0 = L, 1 = R

Every address in [0, 2^addr_bits) has a row. Addresses with no transition --
either an undefined (state, symbol) pair or a padding address that no real
state/symbol maps to -- get an all-zero row. That is not a dodge: an all-zero
row drives the machine to state index 0 with a blank write, so state index 0
is reserved for the reject state. A circuit that lands on an unspecified
address therefore rejects, which is exactly what the reference simulator does
for a missing transition.
"""

from __future__ import annotations

from dataclasses import dataclass

from tm import Machine


@dataclass
class RomTable:
    """A fully materialised ROM: rows[address] = tuple of output bits."""

    rows: list[tuple[int, ...]]
    addr_bits: int
    out_bits: int
    state_bits: int
    symbol_bits: int
    state_index: dict[str, int]
    symbol_index: dict[str, int]

    def set_bits(self) -> int:
        """Number of diodes the physical matrix needs."""
        return sum(sum(r) for r in self.rows)

    def density(self) -> float:
        return self.set_bits() / (len(self.rows) * self.out_bits)

    def address_of(self, state: str, symbol: str) -> int:
        return (self.state_index[state] << self.symbol_bits) | self.symbol_index[symbol]

    def decode(self, address: int) -> tuple[int, int, int]:
        """Inverse of the encoding: (next_state_idx, write_symbol_idx, dir_bit)."""
        bits = self.rows[address]
        ns = _bits_to_int(bits[: self.state_bits])
        ws = _bits_to_int(bits[self.state_bits : self.state_bits + self.symbol_bits])
        return ns, ws, bits[-1]

    def pretty(self, machine: Machine, limit: int = 32) -> str:
        """Human-readable dump -- paste into the report as a figure."""
        inv_s = {v: k for k, v in self.state_index.items()}
        inv_y = {v: k for k, v in self.symbol_index.items()}
        out = [
            f"{'addr':>4}  {'state':<8} {'read':<5} | {'bits':<{self.out_bits + 2}} "
            f"-> {'next':<8} {'write':<5} dir"
        ]
        for a, bits in enumerate(self.rows):
            if a >= limit:
                out.append(f"  ... {len(self.rows) - limit} more rows")
                break
            s_i, y_i = a >> self.symbol_bits, a & ((1 << self.symbol_bits) - 1)
            st = inv_s.get(s_i, "-")
            sy = inv_y.get(y_i, "-")
            ns, ws, d = self.decode(a)
            bitstr = "".join(str(b) for b in bits)
            out.append(
                f"{a:>4}  {st:<8} {sy:<5} | {bitstr:<{self.out_bits + 2}} "
                f"-> {inv_s.get(ns, '?'):<8} {inv_y.get(ws, '?'):<5} {'R' if d else 'L'}"
            )
        return "\n".join(out)


def _int_to_bits(value: int, width: int) -> tuple[int, ...]:
    return tuple((value >> (width - 1 - i)) & 1 for i in range(width))


def _bits_to_int(bits: tuple[int, ...]) -> int:
    v = 0
    for b in bits:
        v = (v << 1) | b
    return v


def build_rom(machine: Machine) -> RomTable:
    """Compile delta into a ROM table.

    State index 0 is forced to the reject state so that an all-zero row (an
    address with no transition) means "reject", matching the simulator's
    treatment of a missing transition.
    """
    states = [machine.reject] + [s for s in machine.states if s != machine.reject]
    symbols = list(machine.tape_alphabet)

    state_index = {s: i for i, s in enumerate(states)}
    symbol_index = {y: i for i, y in enumerate(symbols)}

    sb = machine.bits_per_state()
    yb = machine.bits_per_symbol()
    addr_bits = sb + yb
    out_bits = sb + yb + 1

    rows: list[tuple[int, ...]] = [(0,) * out_bits] * (1 << addr_bits)
    rows = [tuple(r) for r in rows]

    for (st, sym), (nxt, wr, mv) in machine.delta.items():
        a = (state_index[st] << yb) | symbol_index[sym]
        rows[a] = (
            _int_to_bits(state_index[nxt], sb)
            + _int_to_bits(symbol_index[wr], yb)
            + (1 if mv == "R" else 0,)
        )

    return RomTable(
        rows=rows,
        addr_bits=addr_bits,
        out_bits=out_bits,
        state_bits=sb,
        symbol_bits=yb,
        state_index=state_index,
        symbol_index=symbol_index,
    )


def simulate_from_rom(
    rom: RomTable,
    machine: Machine,
    word: str,
    tape_length: int = 32,
    max_steps: int = 10_000,
) -> bool:
    """Run the machine using ONLY the ROM table, the way the circuit will.

    No dict lookups into delta, no symbol names -- just integer addresses and
    output bits, exactly the information the redstone has. If this disagrees
    with the reference simulator, the encoding is wrong, and that is a bug the
    circuit would have inherited.
    """
    inv_y = {v: k for k, v in rom.symbol_index.items()}
    blank_i = rom.symbol_index["_"]
    sentinel_i = rom.symbol_index[">"]

    tape = [sentinel_i] + [rom.symbol_index[c] for c in word]
    tape += [blank_i] * (tape_length - len(tape))

    state_i = rom.state_index[machine.start]
    accept_i = rom.state_index[machine.accept]
    reject_i = rom.state_index[machine.reject]
    head = 0

    for _ in range(max_steps):
        if state_i == accept_i:
            return True
        if state_i == reject_i:
            return False
        addr = (state_i << rom.symbol_bits) | tape[head]
        ns, ws, d = rom.decode(addr)
        tape[head] = ws
        state_i = ns
        head += 1 if d else -1
        if head < 0 or head >= tape_length:
            raise RuntimeError("head left the tape")
    return False


if __name__ == "__main__":
    import sys
    from pathlib import Path

    path = sys.argv[1] if len(sys.argv) > 1 else "machines/parity.json"
    m = Machine.from_json(path)
    rom = build_rom(m)
    print(f"{m.name}: {len(rom.rows)} rows x {rom.out_bits} bits, "
          f"{rom.set_bits()} diodes ({100 * rom.density():.0f}% density)")
    print()
    print(rom.pretty(m))
