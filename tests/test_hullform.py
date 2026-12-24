"""core.hullform grid/outside (used by analyze.as_vehicle)."""
import sys
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "enforcer_lab"
sys.path.insert(0, str(LAB))

try:
    import numpy as np
    HAS_NP = True
except ImportError:
    HAS_NP = False


class FakePart:
    def __init__(self, cells):
        self._cells = cells

    def cells(self):
        return self._cells


class FakeItem:
    def __init__(self, cells):
        self.p = FakePart(cells)


class FakeShip:
    def __init__(self, cells):
        self.items = [FakeItem([c]) for c in cells]


@unittest.skipUnless(HAS_NP, "numpy is not installed")
class TestHullform(unittest.TestCase):
    def test_grid_and_outside(self):
        from core.hullform import grid, outside
        # hollow 5x5x5 shell: border cells occupied, interior cavity empty
        cells = [(x, y, z) for x in range(5) for y in range(5) for z in range(5)
                 if x in (0, 4) or y in (0, 4) or z in (0, 4)]
        g, lo = grid(FakeShip(cells))
        self.assertEqual(g.shape, (5, 5, 5))
        self.assertEqual(lo.tolist(), [0, 0, 0])
        self.assertTrue(g[0, 0, 0])
        self.assertFalse(g[2, 2, 2])
        o = outside(g)
        self.assertFalse(o[2, 2, 2])  # cavity is not reachable from outside

    def test_outside_reaches_open_space(self):
        from core.hullform import grid, outside
        g, _ = grid(FakeShip([(0, 0, 0), (2, 0, 0)]))
        o = outside(g)
        self.assertTrue(o[1, 0, 0])


if __name__ == "__main__":
    unittest.main()
