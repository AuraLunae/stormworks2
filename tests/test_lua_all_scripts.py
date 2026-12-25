"""Actually execute every Lua script in circuits/ (and in the built
gun/Enforcer_work.xml) under lupa, with the Stormworks API mocked
(input/output/property/screen). This is not the game server: it proves
the Lua code itself runs for thousands of ticks without errors and
that the fire-control chain leads moving targets, including weave,
turning, target-switch jumps and noisy stepped radar positions.
"""
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "enforcer_lab"
sys.path.insert(0, str(LAB))

try:
    import lupa.lua53 as _lupa
    HAS_LUPA = True
except ImportError:
    HAS_LUPA = False

# NB: the mock registry must not live in _G: 6_Autoloader_script2.lua
# legitimately (in the game, where property.* are C functions) assigns
# its HUD green component to the global _G, overwriting the Lua _G table.
MOCK = """
__LAB_REG__={inn={}, inb={}, out={}, outb={}, prop={}, propb={}, draws=0, prop_default=0}
input={getNumber=function(n) return __LAB_REG__.inn[n] or 0 end, getBool=function(n) return __LAB_REG__.inb[n] or false end}
output={setNumber=function(n,v) __LAB_REG__.out[n]=v end, setBool=function(n,v) __LAB_REG__.outb[n]=v end}
property={getNumber=function(n) local v=__LAB_REG__.prop[n] if v~=nil then return v end return __LAB_REG__.prop_default or 0 end,
          getBool=function(n) local v=__LAB_REG__.propb[n] if v~=nil then return v end return false end}
screen={getWidth=function() return 96 end, getHeight=function() return 64 end,
        setColor=function(...) end, drawRectF=function(...) end, drawRect=function(...) end,
        drawLine=function(...) end, drawCircle=function(...) end,
        drawText=function(...) __LAB_REG__.draws=__LAB_REG__.draws+1 end, drawTextBox=function(...) __LAB_REG__.draws=__LAB_REG__.draws+1 end}
"""


def make(code, propn=None, propb=None, prop_default=0):
    rt = _lupa.LuaRuntime()
    rt.execute(MOCK)
    reg = rt.globals()["__LAB_REG__"]
    reg["prop"] = rt.table_from(propn or {})
    reg["propb"] = rt.table_from(propb or {})
    reg["prop_default"] = prop_default
    rt.execute(code)
    return rt


def tick(rt, nums=None, bools=None, draw=False):
    reg = rt.globals()["__LAB_REG__"]
    reg["inn"] = rt.table_from(nums or {})
    reg["inb"] = rt.table_from(bools or {})
    rt.execute("__LAB_REG__.out={}; __LAB_REG__.outb={}")
    rt.globals()["onTick"]()
    if draw:
        f = rt.globals()["onDraw"]
        if f is not None:
            f()
    out, outb = reg["out"], reg["outb"]
    return ({i: out[i] for i in range(1, 41)}, {i: outb[i] for i in range(1, 41)})


def finite(x):
    return x is not None and math.isfinite(x)


MATH1 = (LAB / "circuits/3_Math_is_hard_101_script1.lua").read_text(encoding="utf-8")
MATH2 = (LAB / "circuits/3_Math_is_hard_101_script2.lua").read_text(encoding="utf-8")
RADAR = (LAB / "circuits/4_Radar_to_XYZ_script1.lua").read_text(encoding="utf-8")
AUTO1 = (LAB / "circuits/6_Autoloader_script1.lua").read_text(encoding="utf-8")
AUTO2 = (LAB / "circuits/6_Autoloader_script2.lua").read_text(encoding="utf-8")
AUTO3 = (LAB / "circuits/6_Autoloader_script3.lua").read_text(encoding="utf-8")

AUTO2_PROPS = {"HUD Scale X": 1, "HUD Scale Y": 1, "HUD Translate X": 0, "HUD Translate Y": 0,
               "HUD R": 255, "HUD G": 255, "HUD B": 255, "HUD Lock Rect Size": 10}
AUTO3_PROPS = {"Range 1": 1000, "Range 2": 2000, "Range 3": 3000, "Range 4": 4000,
               "Rotate Duration": 20, "Tracking FOV": 0.13}


def chain(script1, script2, pos_fn, seconds):
    """Run script2+script1 chained as in the vehicle. pos_fn(tick) -> measured
    (east, up, ahead) position. Upstream IN4/IN5 get the per-tick delta of
    the measured position, as the Instrument Panel delta blocks produce."""
    rt1 = make(script1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True})
    rt2 = make(script2, {"target pos input mode": 0, "target speed input mode": 0,
                         "base speed input mode": 2}, {"wind correction": True})
    turret = 0.0
    extra = {}
    prev = None
    hist = []
    for tickno in range(int(seconds * 60)):
        x, y, z = pos_fn(tickno)
        dx = x - prev[0] if prev else 0.0
        dr = z - prev[2] if prev else 0.0
        prev = (x, y, z)
        inn = {1: x, 2: z, 3: y, 4: dx, 5: dr, 15: turret, 18: 0.25}
        inn.update(extra)
        o2, _ = tick(rt2, inn)
        o1, _ = tick(rt1, {n: o2[n] for n in range(1, 9)})
        extra = {25: o1[25], 26: o1[26], 27: o1[27]}  # eta/rot/elev feedback to script2, as wired in the micro
        f = max(-0.5, min(0.5, -60 * o2[9]))
        turret += f * 0.25 / 60
        hist.append(dict(t=(tickno + 1) / 60, yaw=turret * 360, vel=(o2[4], o2[5], o2[6]),
                         rot9=o2[9], on10=o2[10], eta=o1[25], elev=o1[27], pos=(x, y, z)))
    return hist


def along_error(last, vx, vz):
    px, py, pz = last["pos"]
    predx, predz = px + vx * last["eta"], pz + vz * last["eta"]
    dh = math.hypot(predx, predz)
    gb = math.radians(last["yaw"])
    aimx, aimz = math.sin(gb) * dh, math.cos(gb) * dh
    spd = math.hypot(vx, vz)
    return ((aimx - predx) * vx + (aimz - predz) * vz) / spd


@unittest.skipUnless(HAS_LUPA, "lupa is not installed (pip install lupa)")
class TestAllScriptsRun(unittest.TestCase):
    def test_every_script_ticks_and_draws(self):
        cases = [
            ("math1", MATH1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True}, True),
            ("math2", MATH2, {"target pos input mode": 0, "target speed input mode": 0, "base speed input mode": 2}, {"wind correction": True}, False),
            ("radar", RADAR, {}, {}, True),
            ("auto1", AUTO1, {}, {}, True),
            ("auto2", AUTO2, AUTO2_PROPS, {}, True),
            ("auto3", AUTO3, AUTO3_PROPS, {}, True),
        ]
        for name, code, pn, pb, draw in cases:
            with self.subTest(script=name):
                rt = make(code, pn, pb)
                for _ in range(120):
                    tick(rt, {1: 100, 2: 100, 3: -28, 5: 10, 6: 20}, {3: True}, draw=draw)
                self.assertIsNotNone(rt.globals()["onTick"])

    def test_radar_to_xyz(self):
        rt = make(RADAR)
        out, _ = tick(rt, {1: 0, 2: 0, 3: 1000, 8: 10, 9: 20, 10: 29})
        self.assertAlmostEqual(out[4], 10, delta=1e-6)
        self.assertAlmostEqual(out[5], 1020, delta=1e-6)
        self.assertAlmostEqual(out[6], 29, delta=1e-6)
        out, _ = tick(rt, {2: -0.25, 3: 1000})   # radar yawed to the east
        self.assertAlmostEqual(out[4], 1000, delta=1)
        self.assertAlmostEqual(out[5], 0, delta=1)
        out, _ = tick(rt, {2: 0.25, 3: 1000})    # west
        self.assertAlmostEqual(out[4], -1000, delta=1)
        out, _ = tick(rt, {1: 0.05, 3: 1000})    # pitched up 18 degrees
        self.assertAlmostEqual(out[6], math.sin(math.radians(18)) * 1000, delta=1)
        self.assertAlmostEqual(out[5], math.cos(math.radians(18)) * 1000, delta=1)

    def test_autoloader_display_script(self):
        rt = make(AUTO1)
        for pitch, yaw, zoom, bearing in [(0.05, 0.1, 0.5, -0.25), (-0.05, -0.1, 0, 0.25), (0, 0, 0, 0)]:
            tick(rt, {1: 1000, 2: bearing, 3: 500, 4: pitch, 5: yaw, 6: zoom}, draw=True)
        self.assertGreater(rt.globals()["__LAB_REG__"]["draws"], 0)

    def test_autoloader_hud_script(self):
        rt = make(AUTO2, AUTO2_PROPS)
        nums = {5: 100, 6: 200, 7: 0.01, 8: 0.01, 29: 0.1, 28: 1000}
        for i in range(11, 26):
            nums[i] = 100
        for blink in (True, False):
            for _ in range(30):
                tick(rt, nums, {3: True, 32: blink}, draw=True)

    def test_autoloader_radar_script_sequence(self):
        rt = make(AUTO3, AUTO3_PROPS)
        last_out, last_outb = {}, {}
        max_ds = 0.0
        for tickno in range(3000):
            nums = {5: 0, 6: 150 if 100 <= tickno < 160 else 0, 7: 0, 8: 0}
            bools = {3: True}
            if tickno == 500:      # press Range button (rect x1 y24 w6 h7)
                bools[1] = True; nums[1] = 3; nums[2] = 27
            if tickno == 700:      # press Lock button (rect x8 y24 w6 h7)
                bools[1] = True; nums[1] = 10; nums[2] = 27
            last_out, last_outb = tick(rt, nums, bools)
            for i in range(11, 16):
                if last_out[i]:
                    max_ds = max(max_ds, last_out[i])
        self.assertGreater(max_ds, 1)                    # echo distances were stored
        self.assertEqual(last_out[28], 2000)             # Range button advanced to Range 2
        self.assertTrue(last_outb[4])                    # lock engaged after button release


@unittest.skipUnless(HAS_LUPA, "lupa is not installed (pip install lupa)")
class TestFcsSweep(unittest.TestCase):
    def test_still_distances(self):
        elevs = []
        for d in (300, 500, 1000, 2000, 3000):
            with self.subTest(dist=d):
                h = chain(MATH1, MATH2, lambda k, d=d: (0.0, -28.0, float(d)), 5)
                last = h[-1]
                self.assertAlmostEqual(last["yaw"], 0.0, delta=0.5)
                self.assertTrue(finite(last["eta"]) and last["eta"] > 0)
                self.assertTrue(all(finite(v) for v in last["vel"]))
                elevs.append(last["elev"])
        self.assertEqual(elevs, sorted(elevs))  # elevation compensation grows with range

    def test_cross_matrix(self):
        for dist, v, sign in [(500, 11.3, 1), (1000, 11.3, 1), (1500, 11.3, 1), (2000, 11.3, 1),
                              (1000, 5.0, 1), (1000, 15.0, 1), (1000, 11.3, -1)]:
            with self.subTest(dist=dist, v=v * sign):
                x0 = -sign * v * 4
                h = chain(MATH1, MATH2, lambda k, x0=x0, v=v * sign, d=dist: (x0 + v * k / 60, -28.0, float(d)), 8)
                err = along_error(h[-1], v * sign, 0.0)
                self.assertTrue(-3 < err < 0.9 * v + 3, f"along-track error {err:.1f} m")
                self.assertAlmostEqual(h[-1]["vel"][0], v * sign, delta=1.0)

    def test_weave_target(self):
        def pos(k):
            t = k / 60
            # segments of 8 s: east 8 s, west 8 s, east ...
            seg = int(t // 8)
            base = -200 + (0 if seg == 0 else 0)
            # integral of +/-11.3 with flips every 8 s, starting at -200
            full = seg * 8
            x = -200 + sum((11.3 if s % 2 == 0 else -11.3) * 8 for s in range(seg))
            x += (11.3 if seg % 2 == 0 else -11.3) * (t - full)
            return (x, -28.0, 1500.0)
        h = chain(MATH1, MATH2, pos, 24)
        at = lambda tt: min(h, key=lambda r: abs(r["t"] - tt))
        self.assertGreater(at(7)["vel"][0], 8)    # eastbound before flip
        self.assertLess(at(9.5)["vel"][0], -8)    # estimator followed the flip within ~1.5 s
        self.assertGreater(at(17.5)["vel"][0], 8)

    def test_turning_target(self):
        R, om = 500.0, 11.3 / 500.0
        def pos(k):
            a = om * k / 60
            return (-R * math.cos(a), -28.0, 1000 + R * math.sin(a))
        h = chain(MATH1, MATH2, pos, 12)
        last = h[-1]
        a = om * 12
        tvx, tvz = R * om * math.sin(a), R * om * math.cos(a)
        self.assertAlmostEqual(last["vel"][0], tvx, delta=3.0)
        self.assertAlmostEqual(last["vel"][2], tvz, delta=3.0)
        self.assertTrue(all(finite(v) for v in last["vel"]))

    def test_target_jump_resets_velocity(self):
        def pos(k):
            x = -100 + 11.3 * k / 60 + (600 if k >= 180 else 0)
            return (x, -28.0, 1000.0)
        h = chain(MATH1, MATH2, pos, 8)
        spike = max(abs(r["vel"][0]) for r in h[180:211])
        self.assertLess(spike, 25)
        self.assertAlmostEqual(h[-1]["vel"][0], 11.3, delta=1.0)

    def test_noisy_positions(self):
        rng = random.Random(42)
        def pos(k):
            return (-100 + 11.3 * k / 60 + rng.uniform(-2, 2), -28.0, 1000 + rng.uniform(-2, 2))
        h = chain(MATH1, MATH2, pos, 8)
        self.assertAlmostEqual(h[-1]["vel"][0], 11.3, delta=4.5)
        err = along_error(h[-1], 11.3, 0.0)
        self.assertTrue(-15 < err < 15, f"along-track error {err:.1f} m")

    def test_weapon_types(self):
        for wt in range(1, 9):
            with self.subTest(weapon_type=wt):
                rt = make(MATH1, {"calc mode": 1, "weapon type": wt}, {"wind correction": True})
                out = {}
                for _ in range(5):
                    out, _ = tick(rt, {2: -28, 3: 1000})
                self.assertTrue(all(finite(out[i]) for i in (25, 26, 27)))
                if wt >= 3:
                    self.assertGreater(out[25], 0)  # reachable: flight time computed

    def test_calc_mode_2_and_wind_guard(self):
        rt = make(MATH1, {"calc mode": 2, "weapon type": 6}, {"wind correction": True})
        out, _ = tick(rt, {1: 100, 2: -28, 3: 1000})
        self.assertTrue(finite(out[26]))  # author's mode 2: no calculation, output stays sane
        rt2 = make(MATH2, {"target pos input mode": 0, "target speed input mode": 0, "base speed input mode": 2}, {"wind correction": True})
        out, _ = tick(rt2, {1: 100, 2: 1000, 3: -28, 18: 0, 20: 10, 21: 0.3})  # top tilt 0: old code divided by sin(0)
        self.assertTrue(finite(out[7]) and finite(out[8]))
        out, _ = tick(rt2, {1: 100, 2: 1000, 3: -28, 18: 0.25, 20: 5, 21: 0})
        # Trial4: the author's full wind term over-aimed by ~5x the real
        # shell drift, so script2 now applies 0.19 of it (see
        # TestTrial4Fixes) -> 0.19*5*cos(0) = 0.95.
        self.assertAlmostEqual(out[8], 0.95, delta=1e-6)


@unittest.skipUnless(HAS_LUPA, "lupa is not installed (pip install lupa)")
class TestTrial2Fixes(unittest.TestCase):
    """Regressions found by running the previous version on the real
    server (Enforcer_試験結果2.zip, see trial2-analysis.md): closing
    targets aimed high, still-target elevation wandered, and a missing
    target swung the turret to a meaningless angle."""

    def s1(self, px, py, pz, sx=0.0, sy=0.0, sz=0.0):
        rt = make(MATH1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True})
        out = {}
        for _ in range(3):
            out, _ = tick(rt, {1: px, 2: py, 3: pz, 4: sx, 5: sy, 6: sz})
        return out

    def test_closing_target_aims_lower_than_still(self):
        still = math.degrees(self.s1(0, -28, 1662)[27])
        closer = math.degrees(self.s1(0, -28, 1662, sz=-11.3)[27])
        away = math.degrees(self.s1(0, -28, 1662, sz=+11.3)[27])
        self.assertLess(closer, still)       # was: closer aimed HIGHER (author iteration overshoot)
        self.assertGreater(away, still)
        still_far = math.degrees(self.s1(0, -28, 2363)[27])
        closer_far = math.degrees(self.s1(0, -28, 2363, sz=-11.2)[27])
        self.assertLess(closer_far, still_far)

    def test_no_target_holds_last_aim(self):
        rt = make(MATH1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True})
        out, _ = tick(rt, {1: 100, 2: -20, 3: 1000})
        rot, elev, eta = out[26], out[27], out[25]
        out, _ = tick(rt, {1: 0, 2: 0, 3: 0})   # radar reports own position when nothing is seen
        self.assertEqual(out[26], rot)
        self.assertEqual(out[27], elev)
        self.assertEqual(out[25], eta)

    def test_vertical_velocity_unused(self):
        # G (trial14): vertical velocity is not used for prediction at
        # all (was damped to 20%). Sea-height bobbing is handled by the
        # ~8 s mean of IN(3) instead.
        rt = make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                          "base speed input mode": 2}, {"wind correction": True})
        out = {}
        for k in range(300):
            out, _ = tick(rt, {1: 0.0, 2: 1000.0, 3: -28.0 + 2.0 * k / 60, 18: 0.25})
        self.assertEqual(out[5], 0.0)          # true +2 m/s, reported as 0
        rt = make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                          "base speed input mode": 2}, {"wind correction": True})
        for k in range(300):
            out, _ = tick(rt, {1: 11.3 * k / 60, 2: 1000.0, 3: -28.0, 18: 0.25})
        self.assertAlmostEqual(out[4], 11.3, delta=1.5)   # horizontal velocity passes through

    def _future_errors(self, h, true_fn, times):
        errs = []
        for ts in times:
            r = h[int(ts * 60)]
            tof = r["eta"]
            fx, fy, fz = true_fn(ts + tof)
            dh = math.hypot(fx, fz); gb = math.radians(r["yaw"])
            ax, az = math.sin(gb) * dh, math.cos(gb) * dh
            e = 0.25
            vx = (true_fn(ts + tof + e)[0] - true_fn(ts + tof - e)[0]) / (2 * e)
            vz = (true_fn(ts + tof + e)[2] - true_fn(ts + tof - e)[2]) / (2 * e)
            sp = math.hypot(vx, vz)
            along = ((ax - fx) * vx + (az - fz) * vz) / sp
            cross = ((ax - fx) * (-vz) + (az - fz) * vx) / sp
            errs.append(math.hypot(along, cross))
        return errs

    def test_still_bobbing_elevation_jitter(self):
        rng = random.Random(7)
        def measured(k):
            t = k / 60
            return (round((0.25 * math.sin(2 * math.pi * t / 3.1 + 1) + rng.gauss(0, 0.15)) / 0.25) * 0.25,
                    -28 + round((0.22 * math.sin(2 * math.pi * t / 3.5) + rng.gauss(0, 0.1)) / 0.25) * 0.25,
                    3000 + round((0.25 * math.sin(2 * math.pi * t / 2.7 + 2) + rng.gauss(0, 0.15)) / 0.25) * 0.25)
        h = chain(MATH1, MATH2, measured, 30)
        elevs = [math.degrees(r["elev"]) for r in h[600:]]
        mean = sum(elevs) / len(elevs)
        std = (sum((e - mean) ** 2 for e in elevs) / len(elevs)) ** 0.5
        self.assertLess(std, 0.025)   # real bench v1: ~0.036 deg std, 0.18 deg range

    def test_tight_turn_and_weave_aim(self):
        R, om = 46.0, 10.3 / 46.0     # bench turn_1500: ~10.3 m/s on a ~46 m circle
        def true_turn(t):
            a = om * t + 2.0
            return (R * math.sin(a), -28.0, 1500 - R * math.cos(a))
        def weave_pos(t):
            return (-200 + 8.5 * t + 9 * math.sin(2 * math.pi * t / 10), -28.0,
                    1500 + 9 * math.sin(2 * math.pi * t / 10 + 1.2))
        for label, true_fn in [("turn", true_turn), ("weave", weave_pos)]:
            with self.subTest(manoeuvre=label):
                rng = random.Random(99)
                def measured(k, true_fn=true_fn):
                    x, y, z = true_fn(k / 60)
                    return (x + rng.gauss(0, 0.15), y + rng.gauss(0, 0.1), z + rng.gauss(0, 0.15))
                h = chain(MATH1, MATH2, measured, 28)
                errs = self._future_errors(h, true_fn, range(6, 26, 2))
                rms = (sum(e * e for e in errs) / len(errs)) ** 0.5
                # B-2: weave RMS ~10.5 m, worst ~17.4 m (turn prediction is
                # gated during half of each weave leg); bounds loosened.
                self.assertLess(rms, 12.0, f"{label} aim RMS {rms:.1f} m")   # synthetic weave swings harder than the bench helm weave
                self.assertLess(max(errs), 19.0, f"{label} worst aim error {max(errs):.1f} m")


@unittest.skipUnless(HAS_LUPA, "lupa is not installed (pip install lupa)")
class TestTrial3Fixes(unittest.TestCase):
    """Trial 3 (fix2 on the real server, Enforcer_試験結果3.zip): the
    Newton solver fixed closing targets and elevation jitter is back
    to author level, but a circling boat still missed 5-10 m sideways
    because the lead assumed straight flight. The estimator now
    rotates the velocity by the estimated turn rate."""

    def test_circling_target_aim(self):
        R, om = 46.0, 10.3 / 46.0     # bench turn_1500: ~10.3 m/s on a ~46 m circle
        def true_turn(t):
            a = om * t + 2.0
            return (R * math.sin(a), -28.0, 1500 - R * math.cos(a))
        rng = random.Random(99)
        def measured(k):
            x, y, z = true_turn(k / 60)
            return (x + rng.gauss(0, 0.15), y + rng.gauss(0, 0.1), z + rng.gauss(0, 0.15))
        h = chain(MATH1, MATH2, measured, 28)
        errs = TestTrial2Fixes()._future_errors(h, true_turn, range(6, 26, 2))
        rms = (sum(e * e for e in errs) / len(errs)) ** 0.5
        # B-2 (trial5): turn prediction restored damped (sign-persistence
        # gate) -- measured RMS 1.6 m, worst 3.1 m; original bounds hold.
        self.assertLess(rms, 3.0, f"turn aim RMS {rms:.1f} m (straight-line lead gave ~6-7 m)")
        self.assertLess(max(errs), 6.0, f"turn worst aim error {max(errs):.1f} m")

    def test_straight_flight_velocity_not_rotated(self):
        # With constant velocity the turn rate is ~0, so the reported
        # velocity must stay put (rotation only kicks in when turning).
        rt = make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                          "base speed input mode": 2}, {"wind correction": True})
        out = {}
        for k in range(600):
            out, _ = tick(rt, {1: 11.3 * k / 60, 2: 1000.0, 3: -28.0, 18: 0.25, 25: 2.2})
        self.assertAlmostEqual(out[4], 11.3, delta=0.6)
        self.assertAlmostEqual(out[6], 0.0, delta=0.6)

    def _script2_rt(self):
        return make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                            "base speed input mode": 2}, {"wind correction": True})

    def test_turn_gate_accepts_sustained_turn(self):
        # B-2: a real sustained turn (om ~0.22 rad/s, one sign) must pass
        # the gate: OMS builds up and OMHOLD exceeds the 1.5 s threshold.
        rt = self._script2_rt()
        R, om = 46.0, 10.3 / 46.0
        for k in range(600):
            a = om * k / 60 + 2.0
            tick(rt, {1: R * math.sin(a), 2: 1500 - R * math.cos(a), 3: -28.0, 25: 2.2})
        g = rt.globals()
        self.assertGreater(g["OMS"], 0.15)
        self.assertGreater(g["OMHOLD"], 300)

    def test_turn_gate_rejects_fast_sign_flips(self):
        # B-2: the false turret-radar oscillation flips om's sign every
        # ~0.7 s. Feed a heading that flips turn rate every 0.7 s for
        # 20 s; the hold counter must never pass the gate threshold.
        rt = self._script2_rt()
        x, z, phi, sgn = 0.0, 1500.0, 0.0, 1.0
        maxhold = 0
        for k in range(1200):
            if k % 42 == 0: sgn = -sgn          # flip every 0.7 s
            phi += sgn * 0.19 / 60
            x += 10 * math.sin(phi) / 60; z += 10 * math.cos(phi) / 60
            tick(rt, {1: x, 2: z, 3: -28.0, 25: 2.2})
            maxhold = max(maxhold, rt.globals()["OMHOLD"])
        self.assertLessEqual(maxhold, 90)


@unittest.skipUnless(HAS_LUPA, "lupa is not installed (pip install lupa)")
class TestTrial4Fixes(unittest.TestCase):
    """Trial 4 (fix3 live-fired, Enforcer_試験結果4.zip; see
    trial4-analysis.md): turn prediction confirmed on the real server.
    Remaining systematics measured from the records: (a) the author's
    wind term aimed a median +19 m off at 16 m/s vs +0.8 m with it off,
    while measured shell drift is only ~2.3 m/1000 m -> apply 0.19 of
    the term, clamped; (b) aim sat a constant ~+0.8 m to the gunner's
    right of centre at all ranges (shells follow the barrel to ~0.1 m);
    (c) aim ~1.0-1.4 m above centre with shells a further +0.6 m high
    past 2000 m; (d) sea-state bobbing jittered the aim height
    (sigma 3.7 m) -> smooth the output height; (e) on the rocking
    bench the aim height followed platform pitch at ~25% -> amplify
    the compensation tilt 1.3x. D (trial10): gain reverted to 1.0x
    for a live A/B comparison (clamp kept); official gain decided
    by the live result."""

    def s1(self, px, py, pz, sx=0.0, sy=0.0, sz=0.0):
        rt = make(MATH1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True})
        out = {}
        for _ in range(3):
            out, _ = tick(rt, {1: px, 2: py, 3: pz, 4: sx, 5: sy, 6: sz})
        return out

    def s2(self, nums, wind=True):
        rt = make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                          "base speed input mode": 2}, {"wind correction": wind})
        out, _ = tick(rt, nums)
        return out

    @staticmethod
    def shell_height(offset, dist):
        # script1's ballistic model (weapon 6: 700 m/s, drag 0.06/s, g 30)
        # with the F3 muzzle origin: shell leaves 5.5 m ahead of the pivot
        # along the barrel; dist is measured from the GPS origin (1.0 m
        # ahead of the pivot). Returns height above the pivot axis when
        # the shell reaches the target plane.
        vh = 700 * math.cos(offset)
        w = dist - (5.5 * math.cos(offset) - 1.0)
        t = -math.log(1 - 0.06 * w / vh) / 0.06
        return 5.5 * math.sin(offset) - 30 * t / 0.06 + (30 / 0.06 + 700 * math.sin(offset)) * (1 - math.exp(-0.06 * t)) / 0.06

    def test_lateral_trim(self):
        # dead ahead: aim rotated to the gunner's left of the point by
        # the 0.8 m aim trim only (fix6's per-round correction is
        # withdrawn -- see TestFix6Withdrawn)
        out = self.s1(0, -28, 1000)
        self.assertAlmostEqual(out[26], math.atan2(0.8, 1000), delta=2e-4)
        # off to the side: same rotation applied to the aim point
        dd = math.hypot(100, 1000); dl = math.atan2(0.8, dd)
        px2 = 100 * math.cos(dl) - 1000 * math.sin(dl)
        pz2 = 100 * math.sin(dl) + 1000 * math.cos(dl)
        out = self.s1(100, -28, 1000)
        self.assertAlmostEqual(out[26], math.atan2(-px2, pz2), delta=1e-3)
        # 3000 m: same 0.8 m trim (metres, so a smaller angle)
        out = self.s1(0, -28, 3000)
        self.assertAlmostEqual(out[26], math.atan2(0.8, 3000), delta=1e-4)

    def test_muzzle_origin_elevations(self):
        # F3 (trial15): correct elevations, stationary target, shell
        # leaving the muzzle (5.5 m ahead of the pivot). Reference
        # table from trial15 sec.2.
        for dist, h, deg in [(500, -3, 0.5417), (1000, -3, 1.6715),
                             (1500, -3, 2.7510), (2000, -3, 3.8752),
                             (3000, -3, 6.3646), (4000, -3, 9.3268),
                             (1500, -20, 2.1004), (3000, -20, 6.0350)]:
            out = self.s1(0, h, dist)
            self.assertAlmostEqual(math.degrees(out[27]), deg, delta=0.003,
                                   msg=f"dist {dist} h {h}")

    def test_height_no_trim(self):
        # F2 (trial14): the old 0.4 m (+0.3 past 2000 m) height drop is
        # gone -- its cause (altimeter 1.25 m below the barrel axis) is
        # fixed in script2 (F), and the +0.3 averaged per-shot random
        # deviation, which we do not correct. Elevation now solves for
        # the reported height itself (lateral 0.8 m trim kept).
        out = self.s1(0, -28, 1000)
        self.assertAlmostEqual(self.shell_height(out[27], 1000), -28.0, delta=0.2)
        out = self.s1(0, -28, 3000)
        self.assertAlmostEqual(self.shell_height(out[27], 3000), -28.0, delta=0.3)

    def test_wind_scaled_and_clamped(self):
        base = {1: 0, 2: 1000, 3: -28, 13: 0, 16: 0, 17: 0, 18: 0.25, 21: 0.25}
        out = self.s2({**base, 20: 16})     # windSpeed 16, full ahead component
        self.assertAlmostEqual(out[7], 0.19 * 16, delta=1e-6)
        self.assertAlmostEqual(out[8], 0.0, delta=1e-6)
        out = self.s2({**base, 20: 100})    # clamped to 30 m/s before scaling
        self.assertAlmostEqual(out[7], 0.19 * 30, delta=1e-6)

    def test_own_speed_not_double_subtracted(self):
        # Handover A (trial5-analysis.md): at 43 kt the gun overled by
        # 1.31-1.49x. For tsim==0 the velocity estimate is already
        # relative (target minus own ship), yet script2 also put
        # -bSpeed into ON(7)/ON(8), which script1 adds again at 0.5x --
        # own speed counted 1.5x. With own velocity +20 m/s on IN(11)
        # (bSpeed.x, identity attitude), ON(7) must be the wind term
        # only; for tsim!=0 the -bSpeed term stays.
        base = {1: 0, 2: 1000, 3: -28, 13: 0, 16: 0, 17: 0, 18: 0.25, 21: 0.25, 20: 16, 11: -20}
        out = self.s2(base)
        self.assertAlmostEqual(out[7], 0.19 * 16, delta=1e-6)
        self.assertAlmostEqual(out[8], 0.0, delta=1e-6)
        rt = make(MATH2, {"target pos input mode": 0, "target speed input mode": 2,
                          "base speed input mode": 2}, {"wind correction": True})
        out, _ = tick(rt, base)
        self.assertAlmostEqual(out[7], 0.19 * 16 - 20, delta=1e-6)

    def test_height_output_smoothing(self):
        # G (trial14): ON(2) averages only the target sea height IN(3)
        # (~8 s, Y_ALPHA=0.002); the gun's own height IN(9) is subtracted
        # fresh every tick (oscillating platform must not be averaged
        # away), and a >25 m jump in IN(3) (target switch) snaps the
        # mean. Values include the F barrel-axis offset (-1.25 m).
        rt = make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                          "base speed input mode": 2})
        out = {}
        for k in range(400):    # moving in x: velocity unlocks after 30 ticks
            out, _ = tick(rt, {1: 11.3 * k / 60, 2: 1000, 3: -28.0, 9: 0,
                               13: 0, 16: 0, 17: 0, 18: 0.25})
        self.assertAlmostEqual(out[2], -29.25, delta=0.01)
        for k in range(30):     # sea-height step: the 8 s mean chases slowly
            out, _ = tick(rt, {1: 11.3 * (400 + k) / 60, 2: 1000, 3: -20.0, 9: 0,
                               13: 0, 16: 0, 17: 0, 18: 0.25})
        self.assertTrue(-29.2 < out[2] < -28.4, f"8s-mean height {out[2]:.2f} after step")
        out, _ = tick(rt, {1: 11.3 * 430 / 60, 2: 1000, 3: -20.0, 9: 5.0,
                           13: 0, 16: 0, 17: 0, 18: 0.25})
        self.assertTrue(out[2] < -33.0, f"gun height not subtracted fresh: {out[2]:.2f}")
        out, _ = tick(rt, {1: 11.3 * 431 / 60, 2: 1000, 3: 10.0, 9: 5.0,
                           13: 0, 16: 0, 17: 0, 18: 0.25})
        self.assertAlmostEqual(out[2], 3.75, delta=0.01)   # jump: mean snapped

    def test_tilt_compensation_gain(self):
        # D (trial10): gain back to 1.0x for a live A/B comparison
        # against the 1.3x version (clamp +-0.06 kept both ways); the
        # live result picks the official gain. 1.3x gave -0.052 here.
        base = {1: 0, 2: 1000, 3: -28, 13: 0, 17: 0, 18: 0.25, 26: 0, 27: 0}
        out = self.s2({**base, 16: 0.0})
        self.assertAlmostEqual(out[10], 0.0, delta=1e-6)   # level: no-op
        out = self.s2({**base, 16: 0.01})                  # 3.6 deg pitch
        self.assertTrue(-0.045 < out[10] < -0.035,
                        f"pitch compensation {out[10]:.3f} (1.0x tilt = -0.040 expected)")


@unittest.skipUnless(HAS_LUPA, "lupa is not installed (pip install lupa)")
class TestFix6Withdrawn(unittest.TestCase):
    """fix6 (per-round launch-offset table indexed by shots fired,
    counted from the gun's Loaded output on IB(1), persisted count
    on IN(9)) is WITHDRAWN. Measured on v1.15.18: with no correction
    the mean offset is only ~1.5 m at 2000 m, a count off by one aims
    worse (~1.8 m), and the count cannot be trusted across save/load
    or rewiring -- IN(9) also turned out to be taken (turret rotation
    value) and Loaded is not wired to the FCS. So script1 is back to
    its fix4 aiming (0.8 m lateral / height trims only): no shot
    table, no counting, no IN(9), no mean correction. These tests pin
    that: the aim must not depend on IB(1) pulses or IN(9) at all."""

    def rt(self):
        return make(MATH1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True})

    def aim(self, rt, dd=2000.0, counter9=0):
        out, _ = tick(rt, {1: 0, 2: -28, 3: dd, 9: counter9}, {})
        return out

    def pulse(self, rt):
        tick(rt, {1: 0, 2: -28, 3: 2000}, {1: True})
        tick(rt, {1: 0, 2: -28, 3: 2000}, {})

    def expect_fix4(self, rt, dd=2000.0, counter9=0):
        out = self.aim(rt, dd=dd, counter9=counter9)
        self.assertAlmostEqual(out[26], math.atan2(0.8, dd), delta=1e-6)
        py = -28.0   # F2 (trial14): no height trim in script1 any more
        self.assertAlmostEqual(TestTrial4Fixes.shell_height(out[27], dd), py, delta=0.3)
        return out

    def test_aim_is_fix4_trims_only(self):
        rt = self.rt()
        self.expect_fix4(rt)
        self.expect_fix4(rt, dd=3000.0)

    def test_no_shot_number_dependence(self):
        rt = self.rt()
        base = self.expect_fix4(rt)
        for _ in range(7): self.pulse(rt)
        after = self.expect_fix4(rt, counter9=41)
        self.assertEqual(base[26], after[26])
        self.assertEqual(base[27], after[27])

    def test_no_mean_correction_either(self):
        # The overall rounds 1-41 mean offset (el +0.0253, az +0.0032
        # deg) must NOT be applied either: exact fix4 aim, tight delta.
        rt = self.rt()
        self.expect_fix4(rt, counter9=100)

class TestHandoverC(unittest.TestCase):
    """Handover C (trial5-analysis.md): with Radar targeting switched
    on and no target seen, the gun must not swing to north (rot=0 and
    offset=0 are the initial globals) nor depress onto own-ship parts
    tens of metres away (carrier case: a part 48.2 m away was treated
    as the target and the gun depressed ~10 deg and fired on it).
    Before the first acquisition script1 now holds the turret's
    current direction passed from script2 on ON(12)/IN(12)
    ((compass - turret sensor) wrapped, radians -- C-2; IN(9) turned
    out to be aim-minus-current error, not the direction), with
    elevation level; the no-target guard widened from <5 m to <60 m. C-3
    (trial9): >6000 m also counts as no target -- on the spawn tick
    the target position is still (0,0) while the base position is
    set, ~31 km away, and aiming there set acquired=true forever,
    parking the gun at the azimuth of map origin."""

    def rt(self):
        return make(MATH1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True})

    def test_hold_direction_before_first_acquisition(self):
        # C-2 (trial8): the hold comes from IN(12) -- script2's current
        # turret direction in radians. IN(9) is aim-minus-current error
        # and must NOT drive the hold (that swung the gun to north).
        rt = self.rt()
        out, _ = tick(rt, {1: 0, 2: -28, 3: 0, 9: 0.99, 12: -1.2})
        self.assertAlmostEqual(out[26], -1.2, delta=1e-9)
        self.assertEqual(out[27], 0)   # elevation level, never down
        # gun moved by hand while still no target: hold follows it
        out, _ = tick(rt, {1: 10, 2: -28, 3: 10, 12: 2.0})
        self.assertAlmostEqual(out[26], 2.0, delta=1e-9)
        self.assertEqual(out[27], 0)

    def test_direction_channel_from_script2(self):
        # ON(12) = ((fCmp - tCmp) wrapped to [-0.5,0.5) turns) * 2pi,
        # fCmp = IN(13) compass, tCmp = IN(15) turret rotation sensor.
        rt = make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                          "base speed input mode": 2}, {"wind correction": True})
        out, _ = tick(rt, {13: 0.0, 15: 0.25})
        self.assertAlmostEqual(out[12], -math.pi / 2, delta=1e-9)
        out, _ = tick(rt, {13: 0.4, 15: -0.4})   # diff 0.8 turns wraps to -0.2
        self.assertAlmostEqual(out[12], -0.4 * math.pi, delta=1e-9)

    def test_own_ship_part_ignored_after_acquisition(self):
        rt = self.rt()
        out, _ = tick(rt, {1: 0, 2: -28, 3: 1000, 9: 0.5})   # acquire at 1000 m
        rot, elev = out[26], out[27]
        # a part 48 m away (own superstructure): aim must hold, not swing down
        out, _ = tick(rt, {1: 0, 2: -5, 3: 48, 9: 0.9})
        self.assertEqual(out[26], rot)
        self.assertEqual(out[27], elev)

    def test_acquires_normally_after_hold(self):
        rt = self.rt()
        tick(rt, {1: 0, 2: -28, 3: 0, 9: 0.25})              # hold phase
        out, _ = tick(rt, {1: 0, 2: -28, 3: 1000, 9: 0.25})  # target appears
        self.assertAlmostEqual(out[26], math.atan2(0.8, 1000), delta=2e-4)

    def test_spawn_tick_far_echo_not_acquired(self):
        # C-3 (trial9 sec.3 hand check): first tick only, target at
        # map origin ~31 km away; then no target with IN(12)=-0.827.
        rt = self.rt()
        tick(rt, {1: 9000, 3: 30000})
        out, _ = tick(rt, {1: 0, 2: -28, 3: 2, 12: -0.827})
        self.assertAlmostEqual(out[26], -0.827, delta=1e-9)  # was -0.0464
        self.assertEqual(out[27], 0)
        out, _ = tick(rt, {1: 0, 2: -28, 3: 1000, 12: -0.827})
        self.assertAlmostEqual(out[26], math.atan2(0.8, 1000), delta=2e-4)

    def test_far_echo_after_acquisition_holds(self):
        rt = self.rt()
        out, _ = tick(rt, {1: 0, 2: -28, 3: 1000, 9: 0.5})
        rot, elev = out[26], out[27]
        out, _ = tick(rt, {1: 9000, 2: -28, 3: 30000, 12: 2.5})
        self.assertEqual(out[26], rot)
        self.assertEqual(out[27], elev)


class TestNextE(unittest.TestCase):
    """Next-goals E/E2: platform tilt predicted ahead to cancel the
    ~0.25 s loop lag that left barrel vertical swing on a rocking
    barge. E used tilt + rate*0.3 (alpha=0.12) and overshot ~25%;
    E2 (trial12) uses slow-mean + 0.8*(now-mean) + rate*0.25 with
    rate smoothing alpha=0.3. Steady or level tilt must behave
    exactly as before (rate 0, fluctuation 0)."""

    BASE = {1: 0, 2: 1000, 3: -28, 13: 0, 17: 0, 18: 0.25, 26: 0, 27: 0}

    def make2(self):
        return make(MATH2, {"target pos input mode": 0, "target speed input mode": 0,
                            "base speed input mode": 2}, {"wind correction": True})

    def test_steady_tilt_unchanged(self):
        rt = self.make2()
        out = {}
        for _ in range(200):
            out, _ = tick(rt, {**self.BASE, 16: 0.01})
        self.assertAlmostEqual(out[10], -0.0398, delta=0.002)  # same as pre-E

    def test_first_tick_no_rate_kick(self):
        rt = self.make2()
        out, _ = tick(rt, {**self.BASE, 16: 0.03})
        self.assertAlmostEqual(out[10], -0.1148, delta=0.002)

    def test_ramp_prediction(self):
        rt = self.make2()
        out = {}
        for k in range(301):
            out, _ = tick(rt, {**self.BASE, 16: 0.0001 * k})   # 0.006 turns/s
        # E2 (0.8 fluct; E3 0.9 reverted, trial14): mean lags the ramp
        # (~0.0074 after 5 s): used = mean + 0.8*(raw-mean) + 0.25*rate
        self.assertAlmostEqual(out[10], -0.1042, delta=0.003)

    def test_sine_pitch_lag_reduced(self):
        # Residual = true tilt minus compensation delayed 0.25 s (the
        # measured loop lag). Prediction must cut it well below the
        # uncompensated lag residual.
        import statistics
        rt = self.make2(); th, comp = [], []
        for k in range(1200):
            t = k / 60
            v = 0.02 * math.sin(2 * math.pi * t / 2.8)   # barge-like pitch
            out, _ = tick(rt, {**self.BASE, 16: v})
            th.append(v); comp.append(-out[10] / 4)
        d = 15                                            # 0.25 s at 60 Hz
        resid = [th[k] - comp[k - d] for k in range(600, 1200)]
        uncomp = [th[k] - th[k - d] for k in range(600, 1200)]
        # E measured 0.55 here; E2/E3-reverted (0.8) 0.012 -- near-exact
        # on this pure sine (recorded barge motion: factor 0.8 chosen)
        self.assertLess(statistics.pstdev(resid), 0.2 * statistics.pstdev(uncomp))


class TestRadarXYZSign(unittest.TestCase):
    """E2-1 (trial12): Radar-to-XYZ script1 had the left-tilt sign
    backwards (author bug): correcting a left heel needs
    left = left*cos + up*sin, but the old code subtracted. It only
    shows when pitched AND rolled together; the azimuth error then
    oscillates and looks like target motion. Fix: tiltLeft negated
    like tiltForward. Sensor orientation unchanged (Lua only)."""

    def test_combined_pitch_roll(self):
        rt = make(RADAR)
        # radar 10 deg up / 20 deg yaw, dist 1000 m, heel+pitch both 6 deg
        out, _ = tick(rt, {1: 10 / 360, 2: -20 / 360, 3: 1000,
                           4: 0, 5: 0, 6: 6 / 360, 7: 6 / 360, 8: 0, 9: 0, 10: 0})
        # correct-sign values; wrong sign gives (118.8, 957.5, +361.7)
        self.assertAlmostEqual(out[4], 359.1, delta=1.5)
        self.assertAlmostEqual(out[5], 925.2, delta=1.5)
        self.assertAlmostEqual(out[6], -123.1, delta=1.5)

    def test_level_unchanged(self):
        rt = make(RADAR)
        out, _ = tick(rt, {1: 10 / 360, 2: -20 / 360, 3: 1000,
                           4: 0, 5: 0, 6: 0, 7: 0, 8: 0, 9: 0, 10: 0})
        d = 1000 * math.cos(math.radians(10))
        self.assertAlmostEqual(out[4], math.sin(math.radians(20)) * d, delta=0.5)
        self.assertAlmostEqual(out[5], math.cos(math.radians(20)) * d, delta=0.5)
        self.assertAlmostEqual(out[6], math.sin(math.radians(10)) * 1000, delta=0.5)


class TestBuiltXmlScripts(unittest.TestCase):
    def test_scripts_extracted_from_built_vehicle_run(self):
        from core import circuits
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "circuits"
            circuits.unpack(LAB / "gun/Enforcer_work.xml", folder)
            s1 = (folder / "3_Math_is_hard_101_script1.lua").read_text(encoding="utf-8")
            s2 = (folder / "3_Math_is_hard_101_script2.lua").read_text(encoding="utf-8")
        self.assertEqual(s1.replace("\r\n", "\n"), MATH1.replace("\r\n", "\n"))
        self.assertEqual(s2.replace("\r\n", "\n"), MATH2.replace("\r\n", "\n"))
        h = chain(s1, s2, lambda k: (-125 + 11.3 * k / 60, -28.0, 962.0), 6)
        err = along_error(h[-1], 11.3, 0.0)
        self.assertTrue(-3 < err < 13, f"along-track error {err:.1f} m")


if __name__ == "__main__":
    unittest.main()
