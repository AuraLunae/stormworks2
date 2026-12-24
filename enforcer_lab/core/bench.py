"""Prepares a gun file for the bench: held still in the air, panel switches worked by push buttons (nobody can touch a screen on a server)."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from .analyze import Ship
from .micro import micro
from .vehicle import IDENTITY, Part, Vehicle
from .xmlio import load

CHANNEL = {"Monitor": 1, "Turret": 2, "Radar targeting": 13, "Master arm": 8, "Single": 6, "Auto": 5}      # the panel's own channels, counted from 1
PANELS = {(-12, 2, 129), (-13, 2, 129), (-14, 2, 129), (-12, 4, 130)}                                        # the author's touch panel


def _sane(s): return re.sub(r'([\s"])(\d\d)="', r'\1m\2="', s)          # rotation numbers 00="1" are no lawful XML names
def _raw(s): return re.sub(r'([\s"])m(\d\d)="', r'\1\2="', s)


def _link(L, t, a, b):
    e = ET.SubElement(L, "logic_node_link", {"type": str(t)} if t else {})
    for k, p in enumerate((a, b)): ET.SubElement(e, f"voxel_pos_{k}", {c: str(v) for c, v in zip("xyz", p) if v})


def prepare(source, folder, trigger="direct", barge=False):
    """trigger: "direct" = a button wired straight to the gun; "author" = the author's own way, by the seat's trigger."""
    folder.mkdir(parents=True, exist_ok=True); tmp = folder / "_gun.xml"; tmp.write_text(_sane(Path(source).read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
    root = load(tmp); ship = Ship(tmp); L = root.find("logic_node_links"); C = root.find("bodies").findall("body")[0].find("components"); add = lambda p: C.append(ET.fromstring(p.xml("4A5058")))
    links = L.findall("logic_node_link"); feeds = []; fire = None; traj = None; autofire = None
    for e, (t, a, b, A, B) in zip(links, ship.wires):
        if A and B and A[1] == "FIRE" and B[1] == "Fire": fire = e, b; autofire = a
        if B and B[1] == "using high trajectory": traj = e, b  # repurposed as the fire pulse (fix6)
        ends = [p for p, X in ((b, B), (a, A)) if X and X[0].p.pos not in PANELS]
        if t == 5 and any(X and X[0].p.pos in PANELS for X in (A, B)): L.remove(e); feeds += ends[:1]
    if not feeds: raise SystemExit("the author's touch panel was not found where it used to be: this file has been rebuilt too much for the bench")
    names = list(CHANNEL); lua = "function onTick() " + " ".join(f"output.setBool({CHANNEL[n]},input.getBool({i}))" for i, n in enumerate(names, 1)) + " end"
    m = micro("Test panel", {n: "bool" for n in names}, {"Panel": "composite"}, lua, (-24, 0, 126)); add(m)
    for i, n in enumerate(names):
        b = Part("button_toggle", (-24, 3, 120 + i), IDENTITY, attrs=dict(custom_name=n)); add(b); _link(L, 0, b.node("Toggled")[0], m.world(m.nodes[n][0]))
    for p in feeds: _link(L, 5, m.world(m.nodes["Panel"][0]), p)
    if traj: L.remove(traj[0])  # the high-trajectory wire gives its pin to the gun's Loaded output (fix6)
    if trigger == "direct":
        if not fire: raise SystemExit("the wire FIRE -> Fire was not found")
        L.remove(fire[0]); b = Part("button_toggle", (-24, 3, 130), IDENTITY, attrs=dict(custom_name="Direct fire")); add(b); _link(L, 0, b.node("Toggled")[0], fire[1])
    try:  # Loaded falls when a round actually leaves -- the only honest shot signal
        gun = next(it for it in ship.items if "Loaded" in it.nodes and "Fire" in it.nodes)
        if traj: _link(L, 0, gun.p.world(gun.nodes["Loaded"][0]), traj[1])
    except Exception: pass  # no Loaded pin found: the FCS shot counter stays at round 1
    add(Part("no_sleep", (-26, 0, 126), IDENTITY))
    for c in C:
        if c.get("d") == "seat_compact": c.find("o").set("custom_name", "Gunner")
    if barge:          # two floats 30 m long, 24 m apart, with beams to the gun's stand: it rolls and pitches with the sea like a ship of some size
        cells = set()
        for side in (-1, 1):
            for a in range(40, 56):
                x = a if side > 0 else -a - 1
                for y in range(-18, -2):
                    for z in range(75, 195):
                        if a in (40, 55) or y in (-18, -3) or z in (75, 194): cells.add((x, y, z))
        for x in range(-40, 40):
            for z0 in (105, 133, 161):
                for z in range(z0, z0 + 4): cells |= {(x, -3, z), (x, -4, z)}
        for q in cells: add(Part("01_block", q, IDENTITY))
    root.set("is_static", "false" if barge else "true"); ET.ElementTree(root).write(tmp, encoding="utf-8", xml_declaration=True)
    text = _raw(tmp.read_text(encoding="utf-8")); (folder / f"gun_{trigger}{'_barge' if barge else ''}.xml").write_text(text, encoding="utf-8"); tmp.unlink(); return text


def box():
    """A closed steel box 24 x 6 m, 5 m high, afloat."""
    v = Vehicle()
    for x in range(-12, 12):
        for y in range(20):
            for z in range(-48, 48):
                if x in (-12, 11) or y in (0, 19) or z in (-48, 47): v.add("01_block", (x, y, z))
    return v.xml()
