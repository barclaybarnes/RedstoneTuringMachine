"""Golden-model Turing machine simulator.

This is the reference implementation every redstone build gets checked against.
It is deliberately boring: no optimisation, no cleverness, just the definition
from the course, so that when the circuit and the simulator disagree you can
assume the circuit is wrong.

Tape convention
---------------
Cell 0 holds a left-end sentinel '>' and the input starts at cell 1. A bounded
one-way-infinite tape is what the redstone build will actually have, so the
simulator models the same thing: `tape_length` cells, and running off the right
end is an explicit error rather than silent growth.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

LEFT_END = ">"
BLANK = "_"


class TapeOverflow(RuntimeError):
    """Head ran off the end of a bounded tape."""


@dataclass
class Machine:
    states: list[str]
    input_alphabet: list[str]
    tape_alphabet: list[str]
    start: str
    accept: str
    reject: str
    # delta[(state, symbol)] = (next_state, write_symbol, direction) where
    # direction is "L" or "R".
    delta: dict[tuple[str, str], tuple[str, str, str]] = field(default_factory=dict)
    name: str = "unnamed"

    @classmethod
    def from_json(cls, path: str | Path) -> "Machine":
        spec = json.loads(Path(path).read_text())
        delta = {}
        for row in spec["delta"]:
            key = (row["state"], row["read"])
            if key in delta:
                raise ValueError(f"duplicate transition for {key} -- delta must be a function")
            delta[key] = (row["next"], row["write"], row["move"])
        m = cls(
            states=spec["states"],
            input_alphabet=spec["input_alphabet"],
            tape_alphabet=spec["tape_alphabet"],
            start=spec["start"],
            accept=spec["accept"],
            reject=spec["reject"],
            delta=delta,
            name=spec.get("name", Path(path).stem),
        )
        m.validate()
        return m

    def validate(self) -> None:
        """Catch the errors that are painful to debug once they are blocks."""
        problems = []
        for s in (self.start, self.accept, self.reject):
            if s not in self.states:
                problems.append(f"state {s!r} not listed in states")
        for sym in self.input_alphabet:
            if sym not in self.tape_alphabet:
                problems.append(f"input symbol {sym!r} missing from tape alphabet")
        for req in (BLANK, LEFT_END):
            if req not in self.tape_alphabet:
                problems.append(f"tape alphabet must contain {req!r}")
        for (st, sym), (nxt, wr, mv) in self.delta.items():
            if st not in self.states:
                problems.append(f"unknown state {st!r} on left of delta")
            if nxt not in self.states:
                problems.append(f"unknown state {nxt!r} on right of delta")
            if sym not in self.tape_alphabet:
                problems.append(f"unknown read symbol {sym!r}")
            if wr not in self.tape_alphabet:
                problems.append(f"unknown write symbol {wr!r}")
            if mv not in ("L", "R"):
                problems.append(f"move must be L or R, got {mv!r}")
        # A halting state with outgoing transitions is almost always a typo.
        for st in (self.accept, self.reject):
            if any(k[0] == st for k in self.delta):
                problems.append(f"halting state {st!r} has outgoing transitions")
        if problems:
            raise ValueError("invalid machine:\n  " + "\n  ".join(problems))

    def bits_per_state(self) -> int:
        return max(1, (len(self.states) - 1).bit_length())

    def bits_per_symbol(self) -> int:
        return max(1, (len(self.tape_alphabet) - 1).bit_length())

    def rom_shape(self) -> tuple[int, int]:
        """(rows, output_width) of the diode-matrix ROM this machine needs.

        Rows = 2^(state bits + symbol bits); output = next state + write symbol
        + one direction bit. Worth checking before you commit to a build size.
        """
        addr = self.bits_per_state() + self.bits_per_symbol()
        return 2**addr, self.bits_per_state() + self.bits_per_symbol() + 1


@dataclass
class Step:
    n: int
    state: str
    head: int
    tape: str

    def __str__(self) -> str:
        marked = self.tape[: self.head] + "[" + self.tape[self.head] + "]" + self.tape[self.head + 1 :]
        return f"{self.n:5d}  {self.state:<10s} {marked}"


@dataclass
class Run:
    accepted: bool
    halted: bool
    steps: int
    final_tape: str
    trace: list[Step]

    @property
    def verdict(self) -> str:
        if not self.halted:
            return "NO HALT (step limit)"
        return "ACCEPT" if self.accepted else "REJECT"


def run(
    machine: Machine,
    word: str,
    tape_length: int = 32,
    max_steps: int = 10_000,
    trace: bool = False,
) -> Run:
    """Run `machine` on `word`. Returns a Run; raises TapeOverflow if the head
    leaves the bounded tape."""
    if len(word) + 2 > tape_length:
        raise TapeOverflow(f"input needs {len(word) + 2} cells, tape has {tape_length}")
    for c in word:
        if c not in machine.input_alphabet:
            raise ValueError(f"{c!r} is not in the input alphabet")

    tape = [LEFT_END] + list(word) + [BLANK] * (tape_length - len(word) - 1)
    state, head, steps = machine.start, 0, 0
    log: list[Step] = []

    while steps < max_steps:
        if trace:
            log.append(Step(steps, state, head, "".join(tape)))
        if state in (machine.accept, machine.reject):
            return Run(state == machine.accept, True, steps, "".join(tape), log)

        key = (state, tape[head])
        if key not in machine.delta:
            # An undefined transition is an implicit reject. The circuit will do
            # the same thing (ROM row is all zeros -> falls through to reject),
            # but flag it so you notice an incomplete table.
            return Run(False, True, steps, "".join(tape), log)

        state, write, move = machine.delta[key]
        tape[head] = write
        head += 1 if move == "R" else -1
        steps += 1

        if head < 0:
            raise TapeOverflow("head moved left past the sentinel -- machine bug")
        if head >= tape_length:
            raise TapeOverflow(f"head ran off the right end at step {steps}")

    return Run(False, False, steps, "".join(tape), log)


def trace_lines(machine: Machine, word: str, **kw) -> list[str]:
    """Trace in the same shape the in-game harness prints, so you can diff."""
    r = run(machine, word, trace=True, **kw)
    return [str(s) for s in r.trace] + [f"      -> {r.verdict}"]


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("usage: tm.py <machine.json> <word> [--trace]")
        raise SystemExit(2)
    m = Machine.from_json(sys.argv[1])
    w = sys.argv[2] if sys.argv[2] != "''" else ""
    if "--trace" in sys.argv:
        print("\n".join(trace_lines(m, w)))
    else:
        r = run(m, w)
        print(f"{m.name}({w!r}) -> {r.verdict} in {r.steps} steps")
        print(f"final tape: {r.final_tape.rstrip('_')}")
