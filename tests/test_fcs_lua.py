"""Offline chain simulation of the two Math-is-hard Lua blocks.

The game server runs under Wine and needs ~3 GB per trial, so the fire
control maths is verified here by running the actual circuit scripts
(script1 = ballistics/lead, script2 = coordinate/turret frame) in lupa,
wired the way the vehicle wires them (script2 outputs 1-8 feed script1;
script1 outputs 26/27 feed back into script2 as IN26/IN27), with an
idealised turret servo: rotational speed input = clamp(-60 * rot9) from
the vehicle's gate_function_small, at an assumed 0.25 turns/s per unit
input. Equilibrium aim does not depend on that rate.

Upstream inputs mimic the bench: target speeds IN4/IN5 arrive as
per-tick deltas from the Instrument Panel delta blocks (position change
per tick, i.e. true velocity / 60), IN6 is unconnected (0).
"""
import math
import sys
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "enforcer_lab"
sys.path.insert(0, str(LAB))

try:
    import lupa.lua53 as _lupa
    HAS_LUPA = True
except ImportError:
    HAS_LUPA = False

SCRIPT1 = (LAB / "circuits/3_Math_is_hard_101_script1.lua").read_text(encoding="utf-8")
SCRIPT2 = (LAB / "circuits/3_Math_is_hard_101_script2.lua").read_text(encoding="utf-8")


def make(code, propn, propb):
    rt = _lupa.LuaRuntime()
    rt.execute("""
input={getNumber=function(n) return _G._in[n] or 0 end, getBool=function(n) return _G._inb[n] or false end}
output={setNumber=function(n,v) _G._out[n]=v end, setBool=function(n,v) _G._outb[n]=v end}
property={getNumber=function(n) return _G._prop[n] or 0 end, getBool=function(n) return _G._propb[n] or false end}
_G._in={}; _G._inb={}; _G._out={}; _G._outb={}
""")
    rt.globals()["_prop"] = rt.table_from(propn)
    rt.globals()["_propb"] = rt.table_from(propb)
    rt.execute(code)
    return rt


def outs(rt, ns):
    t = rt.globals()["_out"]
    return {n: t[n] for n in ns}


def simulate(px, pz, vx=0.0, vz=0.0, py=-28.0, seconds=8, step_ticks=1):
    """Run the chained scripts; target starts at (px,py,pz) moving (vx,vz) m/s
    (x=east, z=ahead). ``step_ticks`` > 1 simulates a radar that only
    updates its position every that many ticks. Returns the last tick's
    script2/script1 outputs and the simulated turret yaw in degrees."""
    rt1 = make(SCRIPT1, {"calc mode": 1, "weapon type": 6}, {"wind correction": True})
    rt2 = make(SCRIPT2, {"target pos input mode": 0, "target speed input mode": 0,
                         "base speed input mode": 2}, {"wind correction": True})
    turret = 0.0  # turns, east positive (IN15 turret rotation sensor)
    extra = {}
    o1 = o2 = None
    eta = 1.5
    for tick in range(int(seconds * 60)):
        mt = (tick // step_ticks) * step_ticks / 60 if step_ticks > 1 else tick / 60
        inn = {1: px + vx * mt, 2: pz + vz * mt, 3: py,
               4: vx / 60, 5: vz / 60, 6: 0,          # delta-per-tick upstream speeds, IN6 unconnected
               7: 0, 8: 0, 9: 0, 10: 0, 11: 0, 12: 0,  # base position / base speeds (static bench)
               13: 0, 14: 0, 15: turret,             # compasses, turret rotation
               16: 0, 17: 0, 18: 0.25, 19: 0,        # tilts
               20: 0, 21: 0, 22: 0}                  # wind, distance
        inn.update(extra)
        rt2.globals()["_in"] = rt2.table_from(inn)
        rt2.execute("_G._out={}")
        rt2.globals()["onTick"]()
        o2 = outs(rt2, range(1, 12))
        if o1 is not None:
            eta = o1[25]
        rt1.globals()["_in"] = rt1.table_from({n: o2[n] for n in range(1, 9)})
        rt1.execute("_G._out={}")
        rt1.globals()["onTick"]()
        o1 = outs(rt1, (25, 26, 27))
        extra = {26: o1[26], 27: o1[27]}
        f = max(-0.5, min(0.5, -60 * o2[9]))
        turret += f * 0.25 / 60
    t = seconds
    return dict(yaw_deg=turret * 360, out2=o2, out1=o1, eta=o1[25],
                pos=(px + vx * t, py, pz + vz * t), vel=(vx, 0.0, vz))


def along_track_error(res):
    """Aim point (turret yaw ray at the target's horizontal distance)
    minus the predicted target position at shell-flight time (eta),
    projected on the velocity direction. Positive = ahead of the target."""
    px, py, pz = res["pos"]
    vx, _, vz = res["vel"]
    spd = math.hypot(vx, vz)
    gb = math.radians(res["yaw_deg"])
    predx, predz = px + vx * res["eta"], pz + vz * res["eta"]
    dh = math.hypot(predx, predz)  # aim ray scaled to the predicted point's distance
    aimx, aimz = math.sin(gb) * dh, math.cos(gb) * dh
    return ((aimx - predx) * vx + (aimz - predz) * vz) / spd


@unittest.skipUnless(HAS_LUPA, "lupa is not installed (pip install lupa)")
class TestFcsChain(unittest.TestCase):
    def test_still_ahead(self):
        r = simulate(0, 962)
        self.assertAlmostEqual(r["yaw_deg"], 0.0, delta=0.5)
        self.assertGreater(r["out1"][27], 0)  # elevation offset (rad) applied
        self.assertTrue(1.2 < r["eta"] < 1.8)

    def test_still_18deg(self):
        r = simulate(500, 1500)
        self.assertAlmostEqual(r["yaw_deg"], math.degrees(math.atan2(500, 1500)), delta=0.5)

    def test_still_45deg_aims_correctly_in_fcs_maths(self):
        # The bench still_45deg trial misses, but given correct inputs the
        # FCS maths itself slews to 45 deg (see lab README): the bench
        # failure is upstream (radar lock/physical), not in these scripts.
        r = simulate(1000, 1000)
        self.assertAlmostEqual(r["yaw_deg"], 45.0, delta=1.0)

    def test_cross_east_gets_lead_despite_delta_speeds(self):
        r = simulate(-125, 962, vx=11.3, seconds=6)
        self.assertAlmostEqual(r["out2"][4], 11.3, delta=0.6)   # estimated east velocity, m/s
        self.assertAlmostEqual(r["out2"][5], 0.0, delta=0.6)    # height velocity
        err = along_track_error(r)
        # ahead of the flight-time prediction by roughly the 0.4 s margin,
        # and far ahead of the old behaviour (about -v*eta = -16 m)
        self.assertTrue(0.5 < err < 10, f"along-track error {err:.1f} m")

    def test_cross_westbound_gets_lead(self):
        r = simulate(125, 962, vx=-11.3, seconds=6)
        self.assertAlmostEqual(r["out2"][4], -11.3, delta=0.6)
        err = along_track_error(r)
        self.assertTrue(0.5 < err < 10, f"along-track error {err:.1f} m")

    def test_away_velocity_axis(self):
        # Ahead motion must come out as the z (ahead) component, not height.
        r = simulate(0, 1000, vz=11.3, seconds=6)
        self.assertAlmostEqual(r["out2"][6], 11.3, delta=0.6)
        self.assertAlmostEqual(r["out2"][5], 0.0, delta=0.6)
        self.assertAlmostEqual(r["yaw_deg"], 0.0, delta=1.0)

    def test_diagonal(self):
        r = simulate(-150, 1500, vx=7.8, vz=8.0, seconds=6)
        self.assertAlmostEqual(r["out2"][4], 7.8, delta=0.8)
        self.assertAlmostEqual(r["out2"][6], 8.0, delta=0.8)
        err = along_track_error(r)
        self.assertTrue(-2 < err < 12, f"along-track error {err:.1f} m")

    def test_stepped_radar_positions(self):
        # Radar position held, then jumping every 0.1 s (10 Hz updates):
        # the windowed velocity estimate must not spike or collapse.
        r = simulate(-125, 962, vx=11.3, seconds=6, step_ticks=6)
        self.assertAlmostEqual(r["out2"][4], 11.3, delta=2.5)
        err = along_track_error(r)
        self.assertTrue(-12 < err < 12, f"along-track error {err:.1f} m")


if __name__ == "__main__":
    unittest.main()
