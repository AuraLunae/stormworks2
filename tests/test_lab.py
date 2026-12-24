"""lab.py counting/aiming helpers and no-game import behaviour."""
import contextlib
import csv
import io
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "enforcer_lab"
sys.path.insert(0, str(LAB))
import lab  # noqa: E402


def track_row(t, px, pz=1000.0, dist=1000.0, gun_brg=0.0):
    # [t, px, py, pz, dist, target_brg, gun_brg, gun_el, gx, gy, gz, mx, my, mz, ammo, hits, dmg]
    return [t, px, 0.0, pz, dist, 0.0, gun_brg, 0.0, 0.0, 29.0, 38.0, 0.0, 29.0, 44.0, 0, 0, 0.0]


class TestCount(unittest.TestCase):
    def test_moving_then_stopped(self):
        track = [track_row(t / 10, min(10 * t / 10, 20.0)) for t in range(51)]
        tof = 1000 / 690
        shells, moving, under = lab.count(track, [1.0, 4.0], [1.0 + tof])
        self.assertEqual((shells, moving, under), (1, 1, 1))

    def test_top_speed_is_the_trials_maximum(self):
        # Speed 4 m/s at both shots, but 10 m/s in between: neither shot is
        # "under way" by the >60%-of-top rule. The old code took the first
        # shot's speed as the top and counted both.
        xs = []
        for i in range(41):
            t = i / 10
            xs.append(4 * t if t < 1 else 4 + 10 * (t - 1) if t < 2 else 14 + 4 * (t - 2))
        track = [track_row(i / 10, xs[i]) for i in range(41)]
        shells, moving, under = lab.count(track, [0.5, 3.5], [])
        self.assertEqual((shells, moving, under), (0, 0, 0))

    def test_empty_track(self):
        self.assertEqual(lab.count([], [1.0], [2.0]), (0, 0, 0))

    def test_gone_counts_as_hit_and_excludes_later_shots(self):
        # A small boat breaks up and despawns when hit (fast_1000 /
        # slow_small_1000 in the real-server trials): the despawn moment
        # is the hit, and shots fired after it are at nothing.
        track = [track_row(t / 10, 10 * t / 10) for t in range(51)]
        tof = 1000 / 690
        shells, moving, under = lab.count(track, [1.0, 4.0], [], gone=1.0 + tof)
        self.assertEqual((shells, moving, under), (1, 1, 1))


class TestAim(unittest.TestCase):
    def _write_case(self, folder):
        # Old-style track file: duplicate header names (読む側は列順で読む).
        with open(folder / "crossx_track.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["秒", "標的X", "標的の高さ", "標的Z", "距離m", "標的の方位(度)", "砲の方位(度)", "砲の上下角(度)",
                        "砲の根元X", "高さ", "Z", "砲口側X", "高さ", "Z", "装填(1=済)", "損傷の回数", "損傷の累計"])
            for i in range(201):
                t = i / 10
                px = -125 + 11.3 * t
                tb = math.degrees(math.atan2(px, 962))
                w.writerow(track_row(t, px, pz=962.0, dist=970.0, gun_brg=tb - 0.6))  # gun 0.6 deg astern
        with open(folder / "crossx_events.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["秒", "出来事", "値1"])
            w.writerow([5.0, "発射", ""])
            w.writerow([12.9, "発射", ""])

    def test_shell_height_error_is_zero_for_ballistic_elevation(self):
        # Elevation solved with the author's own ballistic formulas must
        # give ~zero height error at the target (900+m ahead of the muzzle).
        def shell_y(a, s):
            drag, g = 0.06, 30.0
            vh = 700 * math.cos(a); t = -math.log(1 - drag * s / vh) / drag
            return 29.0 - g * t / drag + (g / drag + 700 * math.sin(a)) * (1 - math.exp(-drag * t)) / drag
        lo, hi = 0.0, 0.2
        for _ in range(80):
            mid = (lo + hi) / 2
            if shell_y(mid, 956.0) < 0.0: lo = mid
            else: hi = mid
        r = track_row(0.0, 0.0)
        r[6] = 0.0; r[7] = math.degrees((lo + hi) / 2)     # gun azimuth / elevation
        r[11], r[12], r[13] = 0.0, 29.0, 44.0              # muzzle (track_row defaults)
        self.assertAlmostEqual(lab._shell_height_error(r, 0.0, 0.0, 1000.0), 0.0, delta=0.5)

    def test_aim_skips_shots_after_gone(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self._write_case(folder)
            with open(folder / "crossx_events.csv", "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["秒", "出来事", "値1"])
                w.writerow([5.0, "発射", ""])
                w.writerow([8.0, "標的が壊れて消えた", ""])
                w.writerow([12.9, "発射", ""])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                lab.aim(str(folder))
            out = buf.getvalue()
        self.assertRegex(out, r"crossx\s+1\s+1\s")

    def test_aim_reports_missing_lead(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self._write_case(folder)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                lab.aim(str(folder))
            out = buf.getvalue()
        self.assertIn("crossx", out)
        # astern of the flight-time position by roughly tof*v + 0.6deg worth:
        self.assertIn("-2.", out)  # lead deficit in the -2.x s range


class TestNoGameNeeded(unittest.TestCase):
    """build/cases must work before the game archives are unpacked."""

    def _run(self, code=None, args=None):
        env = dict(os.environ, STORMWORKS_DIR="/nonexistent-stormworks")
        cmd = [sys.executable] + (args or ["-c", code])
        return subprocess.run(cmd, cwd=LAB, env=env, capture_output=True, text=True, timeout=120)

    def test_cases_command_without_game(self):
        r = self._run(args=[str(LAB / "lab.py"), "cases"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("cross_1000", r.stdout)

    def test_build_command_without_game(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            work = Path(d) / "enforcer_lab"
            shutil.copytree(LAB, work, ignore=shutil.ignore_patterns(
                "results", "work", "game", "__pycache__", "*.pyc"))
            env = dict(os.environ, STORMWORKS_DIR="/nonexistent-stormworks")
            r = subprocess.run([sys.executable, str(work / "lab.py"), "build"],
                               cwd=work, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("できました", r.stdout)
            self.assertTrue((work / "gun/Enforcer_work.xml").is_file())

    def test_part_lookup_without_game_gives_clear_error(self):
        code = ("import sys; sys.path.insert(0, %r); from core.parts import part; part('button_toggle')" % str(LAB))
        r = self._run(code=code)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Stormworks files not found", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
