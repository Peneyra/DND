"""Deterministic dice.

Every roll is derived from (session seed, roll index), so a session can be replayed
exactly from its event log and resuming across separate CLI runs stays reproducible.
"""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field

_TERM = re.compile(r"([+-]?)\s*(?:(\d*)d(\d+)(kh\d+|kl\d+)?|(\d+))", re.I)


@dataclass
class Roll:
    expr: str
    index: int
    total: int
    dice: list[list[int]] = field(default_factory=list)  # one list per dice term, all faces rolled
    kept: list[list[int]] = field(default_factory=list)
    modifier: int = 0

    def __str__(self) -> str:
        parts = []
        for d, k in zip(self.dice, self.kept):
            parts.append(str(d) if d == k else f"{d}->{k}")
        mod = f" {'+' if self.modifier >= 0 else '-'} {abs(self.modifier)}" if self.modifier else ""
        return f"{self.expr}: {' '.join(parts)}{mod} = {self.total}"


def rng_for(seed: str, index: int) -> random.Random:
    digest = hashlib.sha256(f"{seed}:{index}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def normalize(expr: str) -> str:
    """Accept shorthands: 'adv'/'dis' suffix on a d20 roll, e.g. 'd20+5 adv'."""
    e = expr.strip().lower().replace(" ", "")
    if e.endswith("adv"):
        e = e[:-3].replace("1d20", "d20").replace("d20", "2d20kh1", 1)
    elif e.endswith("dis"):
        e = e[:-3].replace("1d20", "d20").replace("d20", "2d20kl1", 1)
    return e


def roll(expr: str, seed: str, index: int) -> Roll:
    e = normalize(expr)
    if not e or _TERM.sub("", e):
        raise ValueError(f"can't parse dice expression: {expr!r}")
    rng = rng_for(seed, index)
    total, modifier, dice, kept = 0, 0, [], []
    for sign, count, sides, keep, flat in _TERM.findall(e):
        mult = -1 if sign == "-" else 1
        if flat:
            modifier += mult * int(flat)
            continue
        n, s = int(count or 1), int(sides)
        if not (1 <= n <= 100 and 2 <= s <= 1000):
            raise ValueError(f"dice out of range: {count}d{sides}")
        faces = [rng.randint(1, s) for _ in range(n)]
        k = faces
        if keep:
            m = int(keep[2:])
            k = sorted(faces, reverse=keep.startswith("kh"))[:m]
        dice.append(faces)
        kept.append(k)
        total += mult * sum(k)
    return Roll(expr=expr, index=index, total=total + modifier, dice=dice, kept=kept, modifier=modifier)
