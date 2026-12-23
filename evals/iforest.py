"""Isolation Forest (Liu, Ting and Zhou, 2008) in plain Python, for the evaluation lab only.
Written here rather than adding scikit-learn and numpy (D92): the baseline needs about 60
lines, and the lab then runs with nothing beyond the standard library."""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

Point = Sequence[float]


def _c(n: int) -> float:
    """Average path length of an unsuccessful search in a binary search tree of n points."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    return 2.0 * (math.log(n - 1) + 0.5772156649) - 2.0 * (n - 1) / n


@dataclass
class _Node:
    size: int
    feature: int = -1
    split: float = 0.0
    left: _Node | None = None
    right: _Node | None = None


def _grow(points: list[Point], depth: int, limit: int, rng: random.Random) -> _Node:
    if depth >= limit or len(points) <= 1:
        return _Node(len(points))
    dims = [
        d for d in range(len(points[0])) if min(p[d] for p in points) < max(p[d] for p in points)
    ]
    if not dims:
        return _Node(len(points))
    d = rng.choice(dims)
    lo, hi = min(p[d] for p in points), max(p[d] for p in points)
    split = rng.uniform(lo, hi)
    left = [p for p in points if p[d] < split]
    right = [p for p in points if p[d] >= split]
    return _Node(len(points), d, split, _grow(left, depth + 1, limit, rng),
                 _grow(right, depth + 1, limit, rng))  # fmt: skip


def _path(node: _Node, x: Point, depth: int = 0) -> float:
    while node.left is not None and node.right is not None:
        node = node.left if x[node.feature] < node.split else node.right
        depth += 1
    return depth + _c(node.size)


class IsolationForest:
    def __init__(self, trees: int = 60, sample: int = 256, seed: int = 0) -> None:
        self.trees, self.sample, self.rng = trees, sample, random.Random(seed)
        self.roots: list[_Node] = []
        self.n = 0

    def fit(self, points: Sequence[Point]) -> IsolationForest:
        pts = list(points)
        self.n = min(self.sample, len(pts))
        limit = math.ceil(math.log2(max(self.n, 2)))
        self.roots = [_grow(self.rng.sample(pts, self.n), 0, limit, self.rng)
                      for _ in range(self.trees)]  # fmt: skip
        return self

    def score(self, x: Point) -> float:
        """Higher is more unusual, between 0 and 1."""
        mean = sum(_path(r, x) for r in self.roots) / len(self.roots)
        return float(2.0 ** (-mean / max(_c(self.n), 1e-9)))
