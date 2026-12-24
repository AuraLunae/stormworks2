"""Voxel occupancy grid and exterior flood fill, used by analyze.as_vehicle.

This module existed only as an import in analyze.py; the functions below
implement what that caller expects: `grid(ship)` returns a boolean array
of occupied cells plus the voxel coordinates of its origin corner, and
`outside(grid)` marks the empty cells reachable from outside the hull
(6-neighbour flood fill, not crossing occupied cells).
"""
from __future__ import annotations
from collections import deque

import numpy as np

DIRS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def grid(ship):
    """(occupied, lo): occupied[x-lo, y-lo, z-lo] is True for every part cell."""
    cells = [c for it in ship.items for c in it.p.cells()]
    if not cells:
        return np.zeros((1, 1, 1), dtype=bool), np.zeros(3, dtype=int)
    lo = np.min(cells, axis=0)
    hi = np.max(cells, axis=0)
    g = np.zeros(tuple((hi - lo + 1).tolist()), dtype=bool)
    for c in cells:
        g[tuple((np.asarray(c) - lo).tolist())] = True
    return g, lo


def outside(g):
    """Boolean array, same shape as g: empty cells reachable from the border."""
    seen = np.zeros(g.shape, dtype=bool)
    if g.size == 0:
        return seen
    border = np.zeros(g.shape, dtype=bool)
    border[0, :, :] = border[-1, :, :] = True
    border[:, 0, :] = border[:, -1, :] = True
    border[:, :, 0] = border[:, :, -1] = True
    q = deque(map(tuple, np.argwhere(border & ~g).tolist()))
    for s in q:
        seen[s] = True
    shape = g.shape
    while q:
        x, y, z = q.popleft()
        for dx, dy, dz in DIRS:
            n = (x + dx, y + dy, z + dz)
            if 0 <= n[0] < shape[0] and 0 <= n[1] < shape[1] and 0 <= n[2] < shape[2] \
                    and not seen[n] and not g[n]:
                seen[n] = True
                q.append(n)
    return seen
