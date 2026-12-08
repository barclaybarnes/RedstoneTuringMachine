"""Emit a Minecraft datapack that builds a structure out of setblock/fill commands.

Why a datapack rather than a .schem: the output is plain text, so it is
diffable, reviewable, and needs no third-party library. The cost is placement
speed, which is what the run-compression and staggering below are for.

Two version-sensitive knobs, both CLI flags, because getting either wrong is
the usual reason a pack silently fails to load:

  pack_format   an integer that must match your game version. If the pack does
                not appear under /datapack list, this is why. Check the current
                value for your version rather than trusting a default.
  function dir  "function" on 1.21+, "functions" on 1.20.6 and earlier.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

Pos = tuple[int, int, int]


@dataclass
class Structure:
    """A sparse set of block placements keyed by absolute coordinate."""

    blocks: dict[Pos, str] = field(default_factory=dict)

    def set(self, x: int, y: int, z: int, block: str) -> None:
        self.blocks[(x, y, z)] = block

    def fill(self, x1: int, y1: int, z1: int, x2: int, y2: int, z2: int, block: str) -> None:
        for x in range(min(x1, x2), max(x1, x2) + 1):
            for y in range(min(y1, y2), max(y1, y2) + 1):
                for z in range(min(z1, z2), max(z1, z2) + 1):
                    self.blocks[(x, y, z)] = block

    def bounds(self) -> tuple[Pos, Pos]:
        xs = [p[0] for p in self.blocks]
        ys = [p[1] for p in self.blocks]
        zs = [p[2] for p in self.blocks]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def volume(self) -> int:
        (x1, y1, z1), (x2, y2, z2) = self.bounds()
        return (x2 - x1 + 1) * (y2 - y1 + 1) * (z2 - z1 + 1)

    def to_commands(self) -> list[str]:
        """Compress into /fill runs along x, emitted bottom-up.

        Bottom-up matters: redstone components pop off if their support block
        is not there yet, so every layer must be placed before the one above.
        """
        cmds: list[str] = []
        # Sort by y first (support before supported), then z, then x.
        keys = sorted(self.blocks, key=lambda p: (p[1], p[2], p[0]))
        i = 0
        while i < len(keys):
            x, y, z = keys[i]
            block = self.blocks[(x, y, z)]
            j = i
            # Extend the run while the next key is x+1 in the same row, same block.
            while (
                j + 1 < len(keys)
                and keys[j + 1] == (keys[j][0] + 1, y, z)
                and self.blocks[keys[j + 1]] == block
            ):
                j += 1
            if j > i:
                x2 = keys[j][0]
                cmds.append(f"fill {x} {y} {z} {x2} {y} {z} {block}")
            else:
                cmds.append(f"setblock {x} {y} {z} {block}")
            i = j + 1
        return cmds


def write_datapack(
    out_dir: str | Path,
    namespace: str,
    functions: dict[str, list[str]],
    pack_format: int,
    description: str = "Generated Turing machine",
    function_dir: str = "function",
) -> Path:
    """Write a datapack. `functions` maps a function path (e.g. "build/part0")
    to its list of commands. Returns the pack root."""
    root = Path(out_dir)
    if root.exists():
        shutil.rmtree(root)
    fn_root = root / "data" / namespace / function_dir
    fn_root.mkdir(parents=True)

    (root / "pack.mcmeta").write_text(
        json.dumps({"pack": {"pack_format": pack_format, "description": description}}, indent=2)
        + "\n"
    )
    for name, cmds in functions.items():
        path = fn_root / f"{name}.mcfunction"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(cmds) + "\n")
    return root


def chunk_build(
    cmds: list[str],
    namespace: str,
    base: str = "build",
    per_file: int = 8000,
    stagger: bool = False,
) -> dict[str, list[str]]:
    """Split a long command list into runnable pieces.

    Without --stagger every piece runs in the same tick, which is fast but can
    exceed maxCommandChainLength (default 65536) and will spike the tick.
    With --stagger each piece schedules the next one a tick later: slower in
    wall-clock terms, far gentler on the server, and it lets you watch the
    machine assemble itself, which is worth something for the presentation.
    """
    parts = [cmds[i : i + per_file] for i in range(0, len(cmds), per_file)]
    out: dict[str, list[str]] = {}
    for idx, part in enumerate(parts):
        body = list(part)
        name = f"{base}/part{idx}"
        if stagger and idx + 1 < len(parts):
            body.append(f"schedule function {namespace}:{base}/part{idx + 1} 1t")
        if stagger and idx + 1 == len(parts):
            body.append(f'tellraw @a {{"text":"[tm] build complete","color":"green"}}')
        out[name] = body

    driver = [f'tellraw @a {{"text":"[tm] placing {len(cmds)} commands...","color":"gray"}}']
    if stagger:
        driver.append(f"function {namespace}:{base}/part0")
    else:
        driver += [f"function {namespace}:{base}/part{i}" for i in range(len(parts))]
        driver.append(f'tellraw @a {{"text":"[tm] build complete","color":"green"}}')
    out[base] = driver
    return out
